#!/usr/bin/env python3
"""Bodha: exact facts about a code change, taken from git.

    bodha.py facts [--base REF] [--repo DIR]

Prints JSON describing what changed: each changed file, the line ranges
added or edited, which repo files each changed file uses or is used by,
and a Mermaid diagram of that neighborhood. Everything here is computed
from git and the source text, never guessed, so a coding assistant can
write the "why" around facts it did not have to invent.

Standard library only. Python 3.9 or newer.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import PurePosixPath

MAX_SCAN_BYTES = 1_000_000  # skip very large files when reading imports
MAX_NEIGHBORS = 8  # per changed file, per direction, to keep the diagram readable

LANGUAGES = {
    ".py": "python",
    ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
    ".ts": "js", ".tsx": "js", ".mts": "js", ".cts": "js",
    ".go": "go",
}
JS_EXTENSIONS = [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"]


def git(repo, *args):
    out = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout


def language(path):
    return LANGUAGES.get(PurePosixPath(path).suffix.lower())


# ---------------------------------------------------------------- changes

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def parse_diff(text):
    """Return {path: {"status", "old_path", "lines": [[start, end], ...]}} from `git diff -U0`."""
    files = {}
    current = None
    old_path = None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            current, old_path = None, None
        elif line.startswith("--- "):
            old_path = None if line == "--- /dev/null" else line[6:]
        elif line.startswith("+++ "):
            if line == "+++ /dev/null":  # deleted file
                current = old_path
                files[current] = {"status": "deleted", "old_path": None, "lines": []}
            else:
                current = line[6:]
                status = "added" if old_path is None else "modified"
                renamed = old_path if old_path not in (None, current) else None
                if renamed:
                    status = "renamed"
                files.setdefault(current, {"status": status, "old_path": renamed, "lines": []})
        elif current and line.startswith("@@"):
            m = HUNK.match(line)
            if m and files[current]["status"] != "deleted":
                start, count = int(m.group(1)), int(m.group(2) or 1)
                if count > 0:
                    files[current]["lines"].append([start, start + count - 1])
    return files


def changed_files(repo, base):
    args = ["diff", "-U0", "--no-color", "--no-ext-diff", "--find-renames"]
    if base:
        args.append(f"{base}...HEAD")
    else:
        args.append("HEAD")
    files = parse_diff(git(repo, *args))
    if not base:  # untracked files are new work too
        for path in git(repo, "ls-files", "--others", "--exclude-standard").splitlines():
            count = count_lines(os.path.join(repo, path))
            files[path] = {"status": "added", "old_path": None,
                           "lines": [[1, count]] if count else []}
    return files


def count_lines(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_SCAN_BYTES)
    except OSError:
        return 0
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


# ---------------------------------------------------------------- imports

PY_IMPORT = re.compile(r"^\s*import\s+([\w.]+(?:\s*,\s*[\w.]+)*)", re.M)
PY_FROM = re.compile(r"^\s*from\s+(\.*)([\w.]*)\s+import\s+([\w*,\s()]+)", re.M)
JS_SPEC = re.compile(
    r"""(?:import\s[^'"]*?from\s*|import\s*\(\s*|require\s*\(\s*|export\s[^'"]*?from\s*|import\s+)['"]([^'"]+)['"]""")
GO_BLOCK = re.compile(r"^\s*import\s*\((.*?)\)", re.M | re.S)
GO_SINGLE = re.compile(r'^\s*import\s+(?:\w+\s+)?"([^"]+)"', re.M)
GO_QUOTED = re.compile(r'"([^"]+)"')


def read_text(repo, path):
    full = os.path.join(repo, path)
    try:
        if os.path.getsize(full) > MAX_SCAN_BYTES:
            return ""
        with open(full, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


class Resolver:
    """Turns import statements into repo file paths. Unresolved imports (packages) are dropped."""

    def __init__(self, repo, tracked):
        self.repo = repo
        self.tracked = set(tracked)
        self.py_modules = {}
        for path in tracked:
            if path.endswith(".py"):
                parts = list(PurePosixPath(path).with_suffix("").parts)
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                for i in range(len(parts)):  # every suffix: src.pkg.mod, pkg.mod, mod
                    self.py_modules.setdefault(".".join(parts[i:]), set()).add(path)
        self.go_module = None
        if os.path.isfile(os.path.join(repo, "go.mod")):
            m = re.search(r"^module\s+(\S+)", read_text(repo, "go.mod"), re.M)
            self.go_module = m.group(1) if m else None
        self.go_dirs = {}
        for path in tracked:
            if path.endswith(".go") and not path.endswith("_test.go"):
                self.go_dirs.setdefault(str(PurePosixPath(path).parent), []).append(path)

    def imports(self, path):
        lang = language(path)
        text = read_text(self.repo, path)
        if lang == "python":
            found = self._python(path, text)
        elif lang == "js":
            found = self._js(path, text)
        elif lang == "go":
            found = self._go(text)
        else:
            found = set()
        found.discard(path)
        return found

    def _py_lookup(self, dotted):
        hits = self.py_modules.get(dotted, set())
        return next(iter(hits)) if len(hits) == 1 else None

    def _python(self, path, text):
        found = set()
        for m in PY_IMPORT.finditer(text):
            for name in m.group(1).split(","):
                hit = self._py_lookup(name.strip())
                if hit:
                    found.add(hit)
        here = PurePosixPath(path).parent
        for m in PY_FROM.finditer(text):
            dots, module, names = m.group(1), m.group(2), m.group(3)
            if dots:  # relative import: resolve against this file's package
                base = here
                for _ in range(len(dots) - 1):
                    base = base.parent
                stem = str(base / module.replace(".", "/")) if module else str(base)
                stem = stem.lstrip("./") if stem != "." else ""
                for cand in (stem + ".py", stem + "/__init__.py"):
                    if cand in self.tracked:
                        found.add(cand)
                if not module:
                    for name in re.findall(r"\w+", names):
                        cand = f"{stem}/{name}.py" if stem else f"{name}.py"
                        if cand in self.tracked:
                            found.add(cand)
            else:
                hit = self._py_lookup(module)
                if hit:
                    found.add(hit)
                for name in re.findall(r"\w+", names):  # from pkg import submodule
                    sub = self._py_lookup(f"{module}.{name}")
                    if sub:
                        found.add(sub)
        return found

    def _js(self, path, text):
        found = set()
        here = PurePosixPath(path).parent
        for spec in JS_SPEC.findall(text):
            if not spec.startswith("."):
                continue  # package import, not a repo file
            target = os.path.normpath(str(here / spec)).replace(os.sep, "/")
            cands = [target] + [target + e for e in JS_EXTENSIONS]
            cands += [f"{target}/index{e}" for e in JS_EXTENSIONS]
            if target.endswith(".js"):  # TypeScript files imported with a .js suffix
                cands += [target[:-3] + e for e in (".ts", ".tsx")]
            for cand in cands:
                if cand in self.tracked:
                    found.add(cand)
                    break
        return found

    def _go(self, text):
        found = set()
        if not self.go_module:
            return found
        specs = GO_SINGLE.findall(text)
        for block in GO_BLOCK.findall(text):
            specs += GO_QUOTED.findall(block)
        for spec in specs:
            if spec == self.go_module or spec.startswith(self.go_module + "/"):
                rel = spec[len(self.go_module):].lstrip("/") or "."
                found.update(self.go_dirs.get(rel, []))
        return found


# ---------------------------------------------------------------- diagram

def node_id(path):
    return "n" + re.sub(r"\W", "_", path)


def mermaid(changed, edges):
    nodes = sorted({p for e in edges for p in e} | set(changed))
    lines = ["graph LR"]
    for path in nodes:
        label = path.replace('"', "'")
        lines.append(f'  {node_id(path)}["{label}"]')
    for src, dst in sorted(edges):
        lines.append(f"  {node_id(src)} --> {node_id(dst)}")
    if changed:
        lines.append("  classDef changed fill:#fde68a,stroke:#b45309,color:#000")
        lines.append("  class " + ",".join(node_id(p) for p in sorted(changed)) + " changed")
    return "\n".join(lines)


# ---------------------------------------------------------------- facts

def facts(repo, base=None):
    repo = git(repo, "rev-parse", "--show-toplevel").strip()
    files = changed_files(repo, base)
    tracked = [p for p in git(repo, "ls-files").splitlines() if language(p)]
    tracked += [p for p, f in files.items() if f["status"] != "deleted" and language(p) and p not in tracked]
    resolver = Resolver(repo, tracked)

    live = sorted(p for p, f in files.items() if f["status"] != "deleted")
    uses = {p: resolver.imports(p) for p in live if language(p)}
    used_by = {p: set() for p in live}
    live_set = set(live)
    for other in tracked:
        imported = uses[other] if other in uses else resolver.imports(other)
        for target in imported & live_set:
            used_by[target].add(other)

    edges = set()
    for p in live:
        for dst in sorted(uses.get(p, ()))[:MAX_NEIGHBORS]:
            edges.add((p, dst))
        for src in sorted(used_by[p])[:MAX_NEIGHBORS]:
            edges.add((src, p))

    out_files = []
    for path in sorted(files):
        f = files[path]
        out_files.append({
            "path": path,
            "status": f["status"],
            "old_path": f["old_path"],
            "language": language(path),
            "lines": f["lines"],
            "uses": sorted(uses.get(path, ())),
            "used_by": sorted(used_by.get(path, ())),
        })
    return {
        "repo": repo,
        "base": base,
        "head": git(repo, "rev-parse", "HEAD").strip(),
        "files": out_files,
        "edges": [list(e) for e in sorted(edges)],
        "mermaid": mermaid(live, edges),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="bodha", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_facts = sub.add_parser("facts", help="print exact facts about the current change as JSON")
    p_facts.add_argument("--base", help="compare HEAD with this ref; default is uncommitted work")
    p_facts.add_argument("--repo", default=".", help="path inside the git repo (default: .)")
    args = parser.parse_args(argv)
    if args.command == "facts":
        json.dump(facts(args.repo, args.base), sys.stdout, indent=2)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
