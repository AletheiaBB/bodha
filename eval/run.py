#!/usr/bin/env python3
"""Evaluate Bodha on real commits from a broad sample of GitHub repos.

    python3 eval/run.py DATASET REPOS_DIR [--per-repo 10] [--out eval/results.json]

DATASET comes from eval/sample.py. REPOS_DIR holds a clone of each repo,
named owner__name, with a few hundred commits of history.

Cases: per repo, up to --per-repo commits that change 1-15 Python,
JavaScript, TypeScript or Go files, not counting vendored or generated
code. Bot commits (Dependabot, Renovate) are skipped. Commits with at
least 200 newer commits come first, so every horizon gets tested. In
"ai" repos only commits whose message says "Co-Authored-By: Claude"
count, so those cases are code an AI assistant wrote.

Experiment 1, file connections. Bodha's links (who imports whom) for the
changed files are compared with ground truth from each language's own
tools: Python's `ast` with its own module search, Go's parser plus
`go list` for package folders, and the TypeScript compiler's reader and
resolver with the project's tsconfig. None of it reuses Bodha's code.

Experiment 2, out-of-date records. At each case's commit a record links
every changed block (and, for Python, the whole enclosing function) and
is stamped. Each record is then checked again 10, 50 and 200 commits
later. Ground truth is `git blame --reverse`: a link is stale when any
of its original lines did not survive unedited. The baseline is a plain
line link with no fingerprint.

Also recorded: crashes, time per `facts` run, and what share of the
source lines changed in each repo's last 100 commits (the AI-written ones
in "ai" repos) are in languages Bodha reads.
"""

import argparse
import ast
import json
import os
import subprocess
import sys
import time
import traceback
import warnings
from pathlib import PurePosixPath

warnings.filterwarnings("ignore", category=SyntaxWarning)  # old escape sequences in repo code
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402

MAX_FILES = 15
MAX_LINKS = 25
HORIZONS = (10, 50, 200)
# Extensions counted as source code for the coverage figure.
SOURCE_EXT = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".go", ".java", ".kt",
              ".rb", ".rs", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".php", ".swift", ".scala", ".vue",
              ".svelte", ".dart", ".lua", ".sh", ".m", ".ex", ".exs", ".clj", ".r", ".jl", ".zig"}


def git(repo, *args, check=True):
    out = subprocess.run(["git", "-c", "core.quotePath=false", "-C", repo, *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {out.stderr.strip()[:200]}")
    return out.stdout


# ------------------------------------------------------------ cases

VENDORED = {"vendor", "node_modules", "third_party", "third-party", "dist", "build", ".yarn", "generated"}
GENERATED_SUFFIXES = (".min.js", ".pb.go", "_pb2.py", ".gen.go", ".generated.ts", ".d.ts")


def written_by_people_or_ai(path):
    """Source a person or an assistant wrote, not vendored or generated code."""
    parts = PurePosixPath(path).parts
    return bool(bodha.language(path)) and not VENDORED & set(parts) and not path.endswith(GENERATED_SUFFIXES)


def pick_cases(repo, group, per_repo):
    """Newest qualifying commits, preferring ones old enough to test every horizon."""
    rows = git(repo, "log", "--first-parent", "--no-merges", "--format=%H%x09%ae%x09%an", "HEAD").splitlines()
    history = [r.split("\t")[0] for r in rows]
    bots = {r.split("\t")[0] for r in rows if "[bot]" in r or "dependabot" in r or "renovate" in r}
    ai = set()
    if group == "ai":
        ai = set(git(repo, "log", "--first-parent", "--no-merges", "-i",
                     "--grep=Co-Authored-By: Claude", "--format=%H", "HEAD").split())
    qualifying = []
    for i, sha in enumerate(history):
        if sha in bots or (group == "ai" and sha not in ai):
            continue
        if not git(repo, "rev-parse", "--verify", "-q", f"{sha}^", check=False).strip():
            continue
        names = [n for n in git(repo, "diff", "--name-only", "-z", f"{sha}^", sha).split("\0") if n]
        if 1 <= sum(map(written_by_people_or_ai, names)) <= MAX_FILES:
            qualifying.append((i, sha))
    picked = []
    for floor in sorted(HORIZONS, reverse=True) + [0]:
        for i, sha in qualifying:
            if i >= floor and sha not in {c["commit"] for c in picked} and len(picked) < per_repo:
                picked.append({"commit": sha, "later": {h: history[i - h] for h in HORIZONS if i - h >= 0}})
    return picked


# ------------------------------------------------------------ ground truth: imports

def py_truth(repo, files, tracked):
    tracked = set(tracked)
    roots = [""] + (["src"] if os.path.isdir(os.path.join(repo, "src")) else [])

    def module_file(base, dotted):
        stem = "/".join(p for p in [base] + dotted.split(".") if p)
        for cand in (stem + ".py", stem + "/__init__.py"):
            if cand in tracked:
                return cand
        return None

    out = {}
    for path in files:
        try:
            with open(os.path.join(repo, path), encoding="utf-8", errors="replace") as fh:
                tree = ast.parse(fh.read())
        except (SyntaxError, ValueError, OSError, RecursionError):
            continue  # unparsable files are skipped on both sides
        found = set()
        here = str(PurePosixPath(path).parent)
        here = "" if here == "." else here
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    hit = next((h for h in (module_file(r, alias.name) for r in roots) if h), None)
                    if hit:
                        found.add(hit)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = PurePosixPath(here)
                    for _ in range(node.level - 1):
                        base = base.parent
                    bases = ["" if str(base) == "." else str(base)]
                else:
                    bases = roots
                for base in bases:
                    hit = module_file(base, node.module) if node.module else None
                    subs = {module_file(base, f"{node.module}.{a.name}" if node.module else a.name)
                            for a in node.names} - {None}
                    if not node.module and not subs and base:
                        hit = module_file(base, "")
                    found |= ({hit} if hit else set()) | subs
                    if hit or subs:
                        break
        found.discard(path)
        out[path] = found
    return out


def go_truth(repo, files, tracked):
    # Every module in the repo, wherever its go.mod sits, listed by Go itself.
    modules = [m for m in git(repo, "ls-files", "-z").split("\0") if PurePosixPath(m).name == "go.mod"
               and not {"vendor", "testdata", "node_modules", "third_party"} & set(PurePosixPath(m).parts)]
    # `go list` may fetch the Go version and modules a repo asks for; it never builds or runs repo code.
    env = dict(os.environ, GOFLAGS="-mod=mod", GOWORK="off", GOTOOLCHAIN="auto")
    dirs = {}
    for mod in modules:
        listed = subprocess.run(["go", "list", "-e", "-find", "-f", "{{.ImportPath}}\t{{.Dir}}", "./..."],
                                cwd=os.path.join(repo, os.path.dirname(mod)), capture_output=True, text=True, env=env)
        for line in listed.stdout.splitlines():
            if "\t" in line:
                imp, d = line.split("\t", 1)
                dirs[imp] = os.path.relpath(d, repo).replace(os.sep, "/")
    if not dirs:
        return {}
    by_dir = {}
    for p in tracked:
        if p.endswith(".go") and not p.endswith("_test.go"):
            by_dir.setdefault(str(PurePosixPath(p).parent), []).append(p)
    parsed = json.loads(subprocess.run(["go", "run", "."], cwd=os.path.join(HERE, "goimports"), capture_output=True,
                                       input="\n".join(os.path.join(repo, f) for f in files), text=True).stdout or "{}")
    out = {}
    for full, specs in parsed.items():
        path = os.path.relpath(full, repo)
        found = set()
        for spec in specs:
            if spec in dirs:
                found.update(by_dir.get(dirs[spec], []))
        found.discard(path)
        out[path] = found
    return out


def js_truth(repo, files, tracked):
    raw = subprocess.run(["node", os.path.join(HERE, "jsimports.js"), repo], input="\n".join(files),
                         capture_output=True, text=True).stdout
    supported = set(tracked)
    return {p: {t for t in targets if t in supported} for p, targets in json.loads(raw or "{}").items()}


TRUTH = {"python": py_truth, "go": go_truth, "js": js_truth}


def truth_edges(repo, changed, tracked):
    edges = set()
    for lang, fn in TRUTH.items():
        lang_files = [p for p in tracked if bodha.language(p) == lang]
        if lang_files:
            for src, dsts in fn(repo, lang_files, tracked).items():
                edges |= {(src, d) for d in dsts if src in changed or d in changed}
    return edges


# ------------------------------------------------------------ experiment 1

def connections(repo, sha):
    git(repo, "checkout", "-q", "--force", sha)
    git(repo, "clean", "-qfdx")
    start = time.perf_counter()
    result = bodha.facts(repo, base=f"{sha}^")
    seconds = time.perf_counter() - start
    changed = {f["path"] for f in result["files"] if f["status"] != "deleted" and f["language"]}
    tracked = [p for p in git(repo, "ls-files", "-z").split("\0") if p and bodha.language(p)]
    ours = {(f["path"], d) for f in result["files"] for d in f["uses"]}
    ours |= {(s, f["path"]) for f in result["files"] for s in f["used_by"]}
    truth = truth_edges(repo, changed, tracked)
    return {"seconds": seconds, "tracked": len(tracked), "ours": len(ours), "truth": len(truth),
            "both": len(ours & truth), "missed": sorted(map(list, truth - ours))[:3],
            "extra": sorted(map(list, ours - truth))[:3]}


# ------------------------------------------------------------ experiment 2

def show(repo, ref, path):
    out = subprocess.run(["git", "-C", repo, "show", f"{ref}:{path}"], capture_output=True)
    return out.stdout.decode("utf-8", errors="replace").splitlines() if out.returncode == 0 else None


def blame_stale(repo, sha, later, path, s, e):
    out = git(repo, "blame", "--reverse", "--porcelain", f"-L{s},{e}", f"{sha}..{later}", "--", path, check=False)
    last = [line[:40] for line in out.splitlines()
            if len(line) > 41 and line[40] == " " and all(c in "0123456789abcdef" for c in line[:40])]
    return not last or any(c != later for c in last)


def enclosing_functions(text, ranges):
    """For Python: the whole def/class around each changed block, the way a person would link it."""
    try:
        tree = ast.parse("\n".join(text))
    except (SyntaxError, ValueError, RecursionError):
        return []
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    picked = set()
    for s, _ in ranges:
        inside = [n for n in nodes if n.lineno <= s <= n.end_lineno]
        if inside:
            n = min(inside, key=lambda n: n.end_lineno - n.lineno)
            picked.add((n.lineno, n.end_lineno))
    return sorted(picked)


def links_for(repo, sha):
    diff = bodha.parse_diff(git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", "--find-renames", f"{sha}^", sha))
    links = []
    for path, f in sorted(diff.items()):
        if not bodha.language(path) or not f["lines"]:
            continue
        before = show(repo, sha, path)
        if before is None:
            continue
        links += [("block", path, s, e, before) for s, e in f["lines"] if e <= len(before)]
        if bodha.language(path) == "python":
            links += [("function", path, s, e, before) for s, e in enclosing_functions(before, f["lines"])]
    return links[:MAX_LINKS]


def staleness(repo, sha, later_by_horizon):
    rows = []
    links = links_for(repo, sha)
    for horizon, later in later_by_horizon.items():
        for kind, path, s, e, before in links:
            stamp = bodha.fingerprint(before[s - 1:e])
            after = show(repo, later, path)
            if after is None:
                verdict, stale, plain_ok = "missing", True, False
            else:
                hits = bodha.find_blocks(after, stamp, e - s + 1)
                if e <= len(after) and bodha.fingerprint(after[s - 1:e]) == stamp:
                    verdict = "ok"
                else:
                    verdict = "moved" if len(hits) == 1 else "ambiguous" if hits else "changed"
                stale = blame_stale(repo, sha, later, path, s, e)
                plain_ok = e <= len(after) and after[s - 1:e] == before[s - 1:e]
            rows.append({"horizon": int(horizon), "kind": kind, "verdict": verdict, "stale": stale,
                         "plain_ok": plain_ok})
    return rows


def coverage(repo, commits):
    """Changed source lines in these commits, and how many are in languages Bodha reads."""
    total = supported = 0
    out = git(repo, "show", "--numstat", "--format=", "--no-renames", *commits) if commits else ""
    for line in out.splitlines():
        added, deleted, path = (line.split("\t") + ["", ""])[:3]
        if added == "-" or PurePosixPath(path).suffix.lower() not in SOURCE_EXT:
            continue
        n = int(added) + int(deleted)
        total += n
        supported += n if bodha.language(path) else 0
    return {"lines": total, "supported": supported}


# ------------------------------------------------------------ run

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset")
    parser.add_argument("repos_dir")
    parser.add_argument("--per-repo", type=int, default=10)
    parser.add_argument("--out", default=os.path.join(HERE, "results.json"))
    args = parser.parse_args()
    with open(args.dataset) as fh:
        dataset = json.load(fh)
    results = []
    for entry in dataset["repos"]:
        repo = os.path.realpath(os.path.join(args.repos_dir, entry["repo"].replace("/", "__")))
        if not os.path.isdir(os.path.join(repo, ".git")):
            results.append({**entry, "status": "not cloned", "cases": []})
            continue
        head = git(repo, "rev-parse", "HEAD").strip()
        record = {**entry, "status": "ok", "head": head, "cases": []}
        recent = git(repo, "rev-list", "--no-merges", "--max-count=100", "HEAD").split()
        if entry["group"] == "ai":  # only the AI-written ones
            recent = git(repo, "log", "--no-merges", "--max-count=100", "-i",
                         "--grep=Co-Authored-By: Claude", "--format=%H", "HEAD").split()
        record["coverage"] = coverage(repo, recent)
        try:
            for case in pick_cases(repo, entry["group"], args.per_repo):
                try:
                    case["connections"] = connections(repo, case["commit"])
                    case["staleness"] = staleness(repo, case["commit"], case["later"])
                except Exception:  # noqa: BLE001 - a crash is a result to report, not to hide
                    case["crash"] = traceback.format_exc(limit=3)
                record["cases"].append(case)
        finally:
            git(repo, "checkout", "-q", "--force", head, check=False)
        results.append(record)
        print(f"{entry['repo']}: {len(record['cases'])} cases", file=sys.stderr)
    with open(args.out, "w") as fh:
        json.dump({"dataset": dataset, "results": results}, fh, indent=1)


if __name__ == "__main__":
    main()
