#!/usr/bin/env python3
"""Bodha: exact facts about a code change, taken from git.

    bodha.py facts [--base REF] [--repo DIR]
    bodha.py stamp RECORD
    bodha.py check RECORD... [--coverage] [--base REF]
    bodha.py show RECORD [--out FILE]

`facts` prints JSON describing what changed: each changed file, the line
ranges added or edited, which repo files each changed file uses or is used
by, and a Mermaid diagram of that neighborhood. Everything is computed
from git and the source text, never guessed, so a coding assistant can
write the "why" around facts it did not have to invent.

`stamp` adds a fingerprint of the cited lines to every code link in a
record. `check` then proves each link still points at those same lines,
reports links whose code moved or changed, and flags hard-to-read
sentences. With --coverage it also requires every changed file to be
explained.

`show` turns a record into a page and opens it in the browser. The page is
a file on this machine; nothing is sent anywhere.

Code links in a record look like [app/db.py:4-9](/app/db.py#L4-L9).
The leading slash means "from the repo root", which GitHub also uses.

Standard library only. Python 3.9 or newer.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path, PurePosixPath

MAX_SCAN_BYTES = 1_000_000  # skip very large files when reading imports
MAX_NEIGHBORS = 8  # per changed file, per direction, to keep the diagram readable

LANGUAGES = {
    ".py": "python",
    ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js",
    ".ts": "js", ".tsx": "js", ".mts": "js", ".cts": "js",
    ".go": "go",
}
PY_PROJECT_FILES = {"pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile"}
JS_EXTENSIONS = [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"]


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's id for "no files yet"


def git(repo, *args, check=True):
    out = subprocess.run(["git", "-c", "core.quotePath=false", "-C", repo, *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0 and check:
        raise SystemExit(f"bodha: git {args[0]} failed: {out.stderr.strip().splitlines()[0] if out.stderr.strip() else ''}")
    return out.stdout if out.returncode == 0 else None


def repo_root(path):
    root = git(path, "rev-parse", "--show-toplevel", check=False)
    if root is None:
        raise SystemExit("bodha: not inside a git repo; run this from your project's folder")
    return root.strip()


def has_commit(repo, ref):
    return git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False) is not None


def language(path):
    return LANGUAGES.get(PurePosixPath(path).suffix.lower())


# ---------------------------------------------------------------- changes

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


def diff_path(raw):
    """A path from a ---/+++ line: drop git's trailing tab and undo C-style quoting."""
    raw = raw.rstrip("\t")
    if raw.startswith('"') and raw.endswith('"'):
        raw = re.sub(r'\\(["\\nt])', lambda m: ESCAPES[m.group(1)], raw[1:-1])
    return raw[2:] if raw[:2] in ("a/", "b/") else raw


def parse_diff(text):
    """Return {path: {"status", "old_path", "lines": [[start, end], ...]}} from `git diff -U0`."""
    files = {}
    current = None
    old_path = None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            current, old_path = None, None
        elif line.startswith("--- "):
            old_path = None if line == "--- /dev/null" else diff_path(line[4:])
        elif line.startswith("+++ "):
            if line == "+++ /dev/null":  # deleted file
                current = old_path
                files[current] = {"status": "deleted", "old_path": None, "lines": []}
            else:
                current = diff_path(line[4:])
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


def diff_target(repo, base):
    if base:
        if not has_commit(repo, base):
            raise SystemExit(f"bodha: --base {base!r} is not a branch, tag or commit in this repo")
        return f"{base}...HEAD"
    return "HEAD" if has_commit(repo, "HEAD") else EMPTY_TREE


def name_status(repo, target):
    """Every changed path with its status, including pure renames and binary files."""
    fields = git(repo, "diff", "--name-status", "-z", "--find-renames", target).split("\0")
    out, i = {}, 0
    while i < len(fields) and fields[i]:
        code = fields[i][0]
        if code in "RC":
            out[fields[i + 2]] = ("renamed" if code == "R" else "added", fields[i + 1])
            i += 3
        else:
            out[fields[i + 1]] = ({"A": "added", "D": "deleted"}.get(code, "modified"), None)
            i += 2
    return out


def binary_paths(repo, target):
    fields = git(repo, "diff", "--numstat", "-z", "--find-renames", target).split("\0")
    out, i = set(), 0
    while i < len(fields) and fields[i]:
        added, deleted, path = (fields[i].split("\t") + ["", ""])[:3]
        if path == "":  # rename: the old and new paths follow as separate fields
            path, i = fields[i + 2], i + 3
        else:
            i += 1
        if added == "-" and deleted == "-":
            out.add(path)
    return out


def is_binary(path):
    try:
        with open(path, "rb") as fh:
            return b"\0" in fh.read(8192)
    except OSError:
        return False


def skill_folder(repo):
    """This skill's folder relative to the repo, or None when it is installed elsewhere."""
    skill = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rel = os.path.relpath(skill, repo).replace(os.sep, "/")
    return None if rel.startswith("..") else rel + "/"


def changed_files(repo, base):
    target = diff_target(repo, base)
    hunks = parse_diff(git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", "--find-renames", target))
    binary = binary_paths(repo, target)
    files = {}
    for path, (status, old_path) in name_status(repo, target).items():
        lines = [] if status == "deleted" or path in binary else hunks.get(path, {}).get("lines", [])
        files[path] = {"status": status, "old_path": old_path, "lines": lines, "binary": path in binary}
    if not base:  # untracked files are new work too, except a freshly copied-in skill
        skill = skill_folder(repo)
        if skill and git(repo, "ls-files", "--", skill):
            skill = None  # part of the project already, so new files in it are real work
        for path in git(repo, "ls-files", "--others", "--exclude-standard", "-z").split("\0"):
            if not path or (skill and path.startswith(skill)):
                continue
            full = os.path.join(repo, path)
            binary_file = is_binary(full)
            count = 0 if binary_file else count_lines(full)
            files[path] = {"status": "added", "old_path": None,
                           "lines": [[1, count]] if count else [], "binary": binary_file}
    return {p: f for p, f in files.items() if not is_record(p)}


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

PY_IMPORT = re.compile(r"^[ \t]*import[ \t]+([\w.]+(?:[ \t]*,[ \t]*[\w.]+)*)", re.M)
PY_FROM = re.compile(r"^[ \t]*from[ \t]+(\.*)([\w.]*)[ \t]+import[ \t]+(\([^)]*\)|[^\n#]+)", re.M)
JS_SPEC = re.compile(
    r"""(?:import\s[^'"]*?from\s*|import\s*\(\s*|require\s*\(\s*|export\s[^'"]*?from\s*|import\s+)['"]([^'"]+)['"]""")
GO_BLOCK = re.compile(r"^\s*import\s*\((.*?)\)", re.M | re.S)
GO_SINGLE = re.compile(r'^\s*import\s+(?:\w+\s+)?"([^"]+)"', re.M)
GO_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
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


VENDORED_DIRS = {"vendor", "node_modules", "testdata", "third_party"}
# Names Python resolves to its own library first. Empty before Python 3.10.
STDLIB = getattr(sys, "stdlib_module_names", frozenset())


def all_paths(repo):
    """Tracked files plus new, not yet added ones."""
    out = git(repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    return sorted({p for p in out.split("\0") if p})


class Resolver:
    """Turns import statements into repo file paths. Unresolved imports (packages) are dropped."""

    def __init__(self, repo, tracked):
        self.repo = repo
        self.tracked = set(tracked)
        self.py_roots, self.py_projects = [""], []
        self.go_modules = []
        for path in all_paths(repo):
            folder, _, name = path.rpartition("/")
            if VENDORED_DIRS & set(folder.split("/")):
                continue
            if name in PY_PROJECT_FILES and folder:
                self.py_projects += [folder, f"{folder}/src"]
            elif name == "go.mod":
                m = re.search(r'^module\s+"?([^\s"]+)', read_text(repo, path), re.M)
                if m:
                    self.go_modules.append((m.group(1), folder))
        # Python imports resolve from the repo root and src/, like a normal install.
        if os.path.isdir(os.path.join(repo, "src")):
            self.py_roots.append("src")
        self.py_projects = sorted(set(self.py_projects))
        self.go_modules.sort(key=lambda m: -len(m[0]))  # the longest module path wins
        self.py_folders = None
        self.js_configs = {}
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

    def _py_file(self, base, dotted):
        stem = "/".join(p for p in [base] + dotted.split(".") if p)
        for cand in (stem + ".py", stem + "/__init__.py"):
            if cand in self.tracked:
                return cand
        return None

    def _py_bases(self, here, module):
        """Folders an absolute import may start from, nearest first.

        That is the folder holding this file's top package, the project folders above
        it, then the repo root and src/. A sibling project counts only when it is the
        one project that has the module, so two services that both have `app` never mix.
        """
        if module.split(".")[0] in STDLIB:
            return self.py_roots
        top = here
        while top and f"{top}/__init__.py" in self.tracked:
            top = top.rpartition("/")[0]
        above = [p for p in self.py_projects if here == p or here.startswith(p + "/")
                 or (p.endswith("/src") and here.startswith(p[:-3]))]
        near = [top] + sorted(above, key=len, reverse=True) + self.py_roots
        first = module.split(".")[0]
        others = [p for p in self.py_projects if p not in near and
                  (self._py_file(p, first) or self._py_folder(f"{p}/{first}"))]
        return list(dict.fromkeys(near)) + (others if len(others) == 1 else [])

    def _py_folder(self, folder):
        if self.py_folders is None:
            self.py_folders = {str(parent) for p in self.tracked if p.endswith(".py")
                               for parent in PurePosixPath(p).parents}
        return folder in self.py_folders

    def _python(self, path, text):
        found = set()
        here = str(PurePosixPath(path).parent)
        here = "" if here == "." else here
        for m in PY_IMPORT.finditer(text):
            for name in m.group(1).split(","):
                for root in self._py_bases(here, name.strip()):
                    hit = self._py_file(root, name.strip())
                    if hit:
                        found.add(hit)
                        break
        for m in PY_FROM.finditer(text):
            dots, module, names = m.group(1), m.group(2), re.findall(r"\w+", m.group(3))
            if dots:  # relative import: resolve against this file's package
                base = PurePosixPath(here)
                for _ in range(len(dots) - 1):
                    base = base.parent
                bases = ["" if str(base) == "." else str(base)]
            else:
                bases = self._py_bases(here, module)
            for base in bases:
                hit = self._py_file(base, module) if module else None
                subs = {self._py_file(base, f"{module}.{n}" if module else n) for n in names} - {None}
                if not module and not subs:  # `from . import name` where name lives in __init__.py
                    hit = self._py_file(base, "") if base else None
                if hit:
                    found.add(hit)
                found |= subs
                if hit or subs:
                    break
        return found

    def _js(self, path, text):
        found = set()
        here = PurePosixPath(path).parent
        for spec in JS_SPEC.findall(text):
            if spec.startswith("."):
                targets = [os.path.normpath(str(here / spec)).replace(os.sep, "/")]
            else:  # a path alias like "@/lib/db", or a package (dropped when nothing matches)
                targets = self._js_alias(str(here), spec)
            for target in targets:
                hit = self._js_file(target)
                if hit:
                    found.add(hit)
                    break
        return found

    def _js_file(self, target):
        cands = [target] + [target + e for e in JS_EXTENSIONS]
        cands += [f"{target}/index{e}" for e in JS_EXTENSIONS]
        if target.endswith(".js"):  # TypeScript files imported with a .js suffix
            cands += [target[:-3] + e for e in (".ts", ".tsx")]
        return next((c for c in cands if c in self.tracked), None)

    def _js_alias(self, folder, spec):
        """Repo paths a non-relative import may point to, from the nearest tsconfig/jsconfig."""
        config = self._js_config(folder)
        if not config:
            return []
        base, paths = config
        out = []
        for pattern, targets in paths.items():
            prefix, star, suffix = pattern.partition("*")
            if star and spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix) + len(suffix):
                middle = spec[len(prefix):len(spec) - len(suffix)]
                out += [os.path.normpath(os.path.join(base, t.replace("*", middle, 1))) for t in targets]
            elif not star and spec == pattern:
                out += [os.path.normpath(os.path.join(base, t)) for t in targets]
        out.append(os.path.normpath(os.path.join(base, spec)))  # baseUrl lets "src/x" mean a repo file
        return [t.replace(os.sep, "/") for t in out if not t.startswith("..")]

    def _js_config(self, folder):
        """(base folder, paths) from the nearest tsconfig.json or jsconfig.json, following "extends"."""
        folder = "" if folder == "." else folder
        if folder in self.js_configs:
            return self.js_configs[folder]
        result = None
        found = False
        for name in ("tsconfig.json", "jsconfig.json"):
            cand = f"{folder}/{name}" if folder else name
            if os.path.isfile(os.path.join(self.repo, cand)):
                result, found = self._js_compiler_paths(cand, set()), True
                break
        if not found and folder:
            parent = str(PurePosixPath(folder).parent)
            result = self._js_config("" if parent == "." else parent)
        self.js_configs[folder] = result
        return result

    def _js_compiler_paths(self, config, seen):
        if config in seen or len(seen) > 5:
            return None
        seen.add(config)
        data = load_jsonc(os.path.join(self.repo, config))
        folder = str(PurePosixPath(config).parent)
        folder = "" if folder == "." else folder
        inherited = None
        extends = data.get("extends")
        for parent in [extends] if isinstance(extends, str) else (extends or []):
            if isinstance(parent, str) and parent.startswith("."):
                parent = os.path.normpath(os.path.join(folder, parent)).replace(os.sep, "/")
                if not parent.endswith(".json"):
                    parent += ".json"
                inherited = self._js_compiler_paths(parent, seen) or inherited
        options = data.get("compilerOptions") or {}
        base_url, paths = options.get("baseUrl"), options.get("paths")
        if base_url is None and paths is None:
            return inherited
        if paths is None and inherited:
            paths = inherited[1]
        base = os.path.normpath(os.path.join(folder, base_url or ".")).replace(os.sep, "/")
        if base_url is None and inherited and options.get("paths") is None:
            base = inherited[0]
        return base, {k: v for k, v in (paths or {}).items() if isinstance(v, list)}

    def _go(self, text):
        found = set()
        text = GO_COMMENT.sub("", text)  # a ")" in a comment must not end the import list
        specs = GO_SINGLE.findall(text)
        for block in GO_BLOCK.findall(text):
            specs += GO_QUOTED.findall(block)
        for spec in specs:
            for module, folder in self.go_modules:
                if spec == module or spec.startswith(module + "/"):
                    target = "/".join(p for p in (folder, spec[len(module):].strip("/")) if p)
                    found.update(self.go_dirs.get(target or ".", []))
                    break
        return found


def load_jsonc(path):
    """Read JSON that may contain comments and trailing commas, as tsconfig files do."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return {}
    out, i, n = [], 0, len(text)
    while i < n:
        if text[i] == '"':  # copy strings whole, so "https://..." is not read as a comment
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end == -1 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(text[i])
            i += 1
    try:
        data = json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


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
    repo = repo_root(repo)
    files = changed_files(repo, base)
    tracked = [p for p in git(repo, "ls-files", "-z").split("\0") if p and language(p)]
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
            "binary": f.get("binary", False),
            "uses": sorted(uses.get(path, ())),
            "used_by": sorted(used_by.get(path, ())),
        })
    return {
        "repo": repo,
        "base": base,
        "head": (git(repo, "rev-parse", "HEAD", check=False) or "").strip() or None,
        "files": out_files,
        "edges": [list(e) for e in sorted(edges)],
        "mermaid": mermaid(live, edges),
    }


# ---------------------------------------------------------------- records

LINK = re.compile(r'\[([^\]]*)\]\((/[^)\s#]+)#L(\d+)(?:-L(\d+))?(?:\s+"h:([0-9a-f]+)")?\)')
WHY_HEADING = re.compile(r"^##\s+Why each part exists\s*$", re.M)
MAX_SENTENCE_WORDS = 30
AI_TELLS = [
    "seamless", "robust", "leverage", "delve", "utilize", "cutting-edge",
    "game-changer", "it's worth noting", "in today's", "not just", "\u2014",
]


# Records with a "How it works" section follow these tighter limits, so they stay easy to read.
MAX_STEPS, MAX_TITLE_WORDS, MAX_PLAIN_WORDS = 6, 10, 20
MAX_SENTENCES = {"intro": 2, "does": 2, "why": 2, "reason": 3, "breaks": 3, "answer": 2}
HARD_WORDS = re.compile(r"\b(abstract(?:s|ion|ions)|agnostic|comprehensive(?:ly)?|decoupl\w+|encapsulat\w+|ensur(?:e|es|ing)|"
                        r"facilitat\w+|holistic|idempoten\w+|instantiat\w+|instantiation|orchestrat\w+|paradigm|"
                        r"propagat\w+|streamlin\w+|subsequent(?:ly)?|utiliz\w+|via)\b", re.I)
STEP = re.compile(r"^\d+\.\s+(\(new\)\s+)?\*\*(.+?)\*\*(?:\s+`([^`]*)`)?[ \t]*\n((?:[ \t]+.*\n?|[ \t]*\n)*)", re.M | re.I)


def parse_record(text):
    """The parts of a record that has a "How it works" section, or None for the older format."""
    head, *rest = re.split(r"^##[ \t]+", text, flags=re.M)
    sections = {}
    for part in rest:
        name, _, body = part.partition("\n")
        sections[name.strip()] = body.strip()
    how = next((n for n in sections if n.lower().startswith("how it works")), None)
    if how is None:
        return None
    title = re.search(r"^#[ \t]+(.+)$", head, re.M)
    steps = []
    for m in STEP.finditer(sections[how] + "\n"):
        body = m.group(4)

        def field(label):
            hit = re.search(rf"^\s*[-*]\s+{label}:\s*(.+(?:\n(?!\s*[-*]\s).+)*)", body, re.M | re.I)
            return re.sub(r"\s*\n\s*", " ", hit.group(1)).strip() if hit else ""

        steps.append({"new": bool(m.group(1)), "title": m.group(2).strip(), "value": m.group(3) or "",
                      "does": field("What it does"), "why": field("Why it['\u2019]s there"), "links": list(links(body))})
    asked = re.match(r"\*\*(.+?)\*\*\s*(.*)", sections.get("Can you explain it back?", ""), re.S)
    return {"title": title.group(1).strip() if title else "", "how": how,
            "intro": head[title.end():].strip() if title else "", "steps": steps,
            "reason": sections.get("Why it was built this way", ""), "breaks": sections.get("What could break", ""),
            "question": asked.group(1).strip() if asked else "", "answer": asked.group(2).strip() if asked else "",
            "also": sections.get("Other files that changed", "")}


def plain_words(record):
    """What makes this record hard to read, in words its writer can act on."""
    problems = []
    if not record["title"] or not record["intro"]:
        problems.append("start with a title, then one or two sentences on what is different now")
    if not record["steps"]:
        problems.append("\"How it works\" has no steps the template would recognize")
    if len(record["steps"]) > MAX_STEPS:
        problems.append(f"{len(record['steps'])} steps is a lot to follow (max {MAX_STEPS})")
    if not record["breaks"]:
        problems.append("no \"What could break\" section")
    texts = [("intro", "the intro", record["intro"]), ("reason", "\"Why it was built this way\"", record["reason"]),
             ("breaks", "\"What could break\"", record["breaks"]), ("answer", "the answer", record["answer"]),
             ("", "the question", record["question"]), ("", "\"Other files that changed\"", record["also"])]
    for i, step in enumerate(record["steps"], 1):
        if len(step["title"].split()) > MAX_TITLE_WORDS:
            problems.append(f"step {i}: title is over {MAX_TITLE_WORDS} words")
        for key, label in (("does", "What it does"), ("why", "Why it's there")):
            if not step[key]:
                problems.append(f"step {i}: missing \"{label}:\"")
            texts.append((key, f"step {i}, \"{label}\"", step[key]))
        if not step["links"]:
            problems.append(f"step {i}: no code link")
        texts.append(("", f"step {i}, title", step["title"]))
    for key, where, text in texts:
        parts = sentences(text)
        if key and len(parts) > MAX_SENTENCES[key]:
            problems.append(f"{where}: {len(parts)} sentences (max {MAX_SENTENCES[key]})")
        for sentence in parts:
            words = len(sentence.split())
            if words > MAX_PLAIN_WORDS:
                problems.append(f"{where}: sentence has {words} words (max {MAX_PLAIN_WORDS}): {sentence[:60]}...")
        prose = " ".join(parts)
        for word in sorted({w.lower() for w in HARD_WORDS.findall(prose)}):
            problems.append(f"{where}: say {word!r} in simpler words")
        for tell in AI_TELLS:
            if tell in prose.lower():
                problems.append(f"{where}: avoid {tell!r}")
    return problems


def link_state(repo, link):
    """(state, first line now). States: ok, moved, repeated, changed, missing, outside, unstamped."""
    lines, size = file_lines(repo, link["path"]), link["end"] - link["start"] + 1
    if lines is None:
        return "missing", None
    if link["start"] < 1 or link["end"] > len(lines) or size < 1:
        hits = find_blocks(lines, link["hash"], size) if link["hash"] and size > 0 else []
        return ("moved", hits[0]) if len(hits) == 1 else ("outside", None)
    if not link["hash"]:
        return "unstamped", link["start"]
    if fingerprint(lines[link["start"] - 1:link["end"]]) == link["hash"]:
        return "ok", link["start"]
    hits = find_blocks(lines, link["hash"], size)
    return ("moved", hits[0]) if len(hits) == 1 else ("repeated" if hits else "changed", None)


def fingerprint(lines):
    text = "\n".join(line.rstrip() for line in lines)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def file_lines(repo, path):
    try:
        with open(os.path.join(repo, path), encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return None


def find_blocks(lines, want, size):
    """1-based starts of every block of `size` lines whose fingerprint is `want`."""
    return [start + 1 for start in range(len(lines) - size + 1)
            if fingerprint(lines[start:start + size]) == want]


def find_block(lines, want, size):
    """The start of the one matching block, or None when there are none or several.

    A block that appears twice (a lone brace, a blank line) cannot say where it went.
    """
    hits = find_blocks(lines, want, size)
    return hits[0] if len(hits) == 1 else None


def links(text):
    for m in LINK.finditer(text):
        start = int(m.group(3))
        end = int(m.group(4) or start)
        yield {
            "match": m,
            "label": m.group(1),
            "path": m.group(2).lstrip("/"),
            "start": start,
            "end": end,
            "hash": m.group(5),
        }


def link_text(link, start, end, digest):
    rng = f"L{start}" if start == end else f"L{start}-L{end}"
    label = f"{link['path']}:{start}" if start == end else f"{link['path']}:{start}-{end}"
    return f'[{label}](/{link["path"]}#{rng} "h:{digest}")'


def stamp(repo, record_path):
    """Add fingerprints to unstamped links. Returns the list of problems that stopped a stamp."""
    with open(record_path, encoding="utf-8") as fh:
        text = fh.read()
    problems, out, last = [], [], 0
    for link in links(text):
        m = link["match"]
        out.append(text[last:m.start()])
        last = m.end()
        lines = file_lines(repo, link["path"])
        if link["hash"]:
            out.append(m.group(0))
        elif lines is None:
            problems.append(f"{link['path']}: file not found")
            out.append(m.group(0))
        elif link["start"] < 1 or link["end"] > len(lines) or link["start"] > link["end"]:
            problems.append(f"{link['path']}:{link['start']}-{link['end']}: outside the file ({len(lines)} lines)")
            out.append(m.group(0))
        else:
            digest = fingerprint(lines[link["start"] - 1:link["end"]])
            out.append(link_text(link, link["start"], link["end"], digest))
    out.append(text[last:])
    with open(record_path, "w", encoding="utf-8") as fh:
        fh.write("".join(out))
    return problems


def sentences(text):
    text = re.sub(r"\[[^\]]*\]\([^)]*\)", "", text)  # links are citations, not prose
    text = re.sub(r"`[^`]*`", "code", text)
    text = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", text, flags=re.M)  # list markers
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def older_format(text):
    """Reading checks for records written before "How it works"."""
    problems = []
    m = WHY_HEADING.search(text)
    body = text[m.end():].split("\n## ", 1)[0] if m else text
    for sentence in sentences(body):
        words = len(sentence.split())
        if words > MAX_SENTENCE_WORDS:
            problems.append(f"sentence has {words} words (max {MAX_SENTENCE_WORDS}): {sentence[:60]}...")
    return problems + [f"avoid {tell!r}" for tell in AI_TELLS if tell in text.lower()]


def check(repo, record_path, coverage=False, base=None):
    """Return a list of problems with one record. Empty means it passes."""
    with open(record_path, encoding="utf-8") as fh:
        text = fh.read()
    name = os.path.relpath(record_path, repo)
    problems = []
    found = list(links(text))
    if not found:
        problems.append(f"{name}: no code links")
    for link in found:
        where = f"{name}: {link['path']}:{link['start']}-{link['end']}"
        state, start = link_state(repo, link)
        size = link["end"] - link["start"] + 1
        if state != "ok":
            problems.append(f"{where}: " + {
                "missing": "file not found",
                "outside": f"outside the file ({len(file_lines(repo, link['path']) or [])} lines)",
                "unstamped": "not stamped; run `bodha.py stamp`",
                "moved": f"code moved to lines {start}-{(start or 0) + size - 1}",
                "repeated": "lines changed; the same text appears in several places, so fix this link by hand",
                "changed": "code changed since this was written",
            }[state])
    record = parse_record(text)
    if record:
        problems += [f"{name}: {p}" for p in plain_words(record)]
    else:
        problems += [f"{name}: {p}" for p in older_format(text)]
    if coverage:
        cited = {link["path"] for link in found}
        changed = {f["path"]: f for f in facts(repo, base)["files"]}
        for i, step in enumerate(record["steps"] if record else [], 1):
            new = any(a <= link["end"] and link["start"] <= b for link in step["links"]
                      for a, b in changed.get(link["path"], {}).get("lines", []))
            if step["links"] and new != step["new"]:
                problems.append(f"{name}: step {i}: " + ("mark it (new), this change touched its code" if new
                                                         else "remove (new), this change did not touch its code"))
        for f in changed.values():
            if f["status"] != "deleted" and f["lines"] and f["path"] not in cited and not is_record(f["path"]):
                problems.append(f"{name}: changed file not explained: {f['path']}")
    return problems


def is_record(path):
    return path.startswith(".bodha/")


def show(repo, record_path, out=None):
    sys.dont_write_bytecode = True  # leave no cache files in the user's skill folder
    import record_page  # only needed here

    page = record_page.build(repo, record_path)
    target = os.path.abspath(out) if out else os.path.join(tempfile.mkdtemp(prefix="bodha-"), "record.html")
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(target)
    # Without a screen, webbrowser may start a text browser and block the terminal.
    if not out and (sys.platform in ("darwin", "win32") or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        webbrowser.open(Path(target).as_uri())
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="bodha", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_facts = sub.add_parser("facts", help="print exact facts about the current change as JSON")
    p_facts.add_argument("--base", help="compare HEAD with this ref; default is uncommitted work")
    p_facts.add_argument("--repo", default=".", help="path inside the git repo (default: .)")
    p_stamp = sub.add_parser("stamp", help="fingerprint the code links in a record")
    p_stamp.add_argument("record")
    p_check = sub.add_parser("check", help="verify records still match the code")
    p_check.add_argument("records", nargs="+")
    p_check.add_argument("--coverage", action="store_true", help="every changed file must be linked")
    p_check.add_argument("--base", help="with --coverage: compare HEAD with this ref")
    p_show = sub.add_parser("show", help="open a record as a page in the browser")
    p_show.add_argument("record")
    p_show.add_argument("--out", help="write the page to this file and do not open it")
    args = parser.parse_args(argv)
    if args.command == "facts":
        json.dump(facts(args.repo, args.base), sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    repo = repo_root(".")
    for record in args.records if args.command == "check" else [args.record]:
        if not os.path.isfile(record):
            raise SystemExit(f"bodha: record not found: {record}")
    if args.command == "show":
        return show(repo, args.record, args.out)
    if args.command == "stamp":
        problems = stamp(repo, args.record)
    else:
        problems = []
        for record in args.records:
            problems += check(repo, record, args.coverage, args.base)
    for problem in problems:
        print(problem)
    if not problems and args.command == "check":
        print(f"ok: {len(args.records)} record(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
