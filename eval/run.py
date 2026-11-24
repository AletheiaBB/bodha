#!/usr/bin/env python3
"""Evaluate Bodha on real commits from public repos.

    python3 eval/run.py REPOS_DIR [--per-repo 15] [--horizon 50]

REPOS_DIR holds git clones (with at least a few hundred commits of
history). For each repo the script picks real commits and runs two
experiments, each scored against an independent ground truth:

1. Links between files. Bodha reads imports with simple pattern
   matching. Ground truth uses each language's own parser: Python's
   `ast`, Go's `go/parser` (eval/goimports) and the TypeScript compiler
   (eval/jsimports.js). Scored as precision and recall over the links
   that touch the changed files.

2. Catching out-of-date records. For each commit, a record links every
   changed hunk and is stamped. The repo then moves `--horizon` commits
   forward. Ground truth is `git blame --reverse`, git's own line
   tracking, which says whether each original line survived unedited. Bodha's verdict comes from the
   same fingerprint logic `check` uses. The baseline is a plain line
   link with no fingerprint, which is what snapshot tools leave behind.

Needs git; Go for Go repos; Node plus the `typescript` package
(on NODE_PATH) for JS/TS repos. Writes eval/results.json and prints a
Markdown summary.
"""

import argparse
import ast
import json
import os
import subprocess
import sys
import time
from pathlib import PurePosixPath

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402

MAX_FILES_PER_COMMIT = 15
MAX_LINKS_PER_COMMIT = 25


def git(repo, *args, check=True):
    out = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if check and out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {out.stderr.strip()}")
    return out.stdout


# ------------------------------------------------------------ case selection

def pick_commits(repo, per_repo, horizon):
    """Commits that change 1..15 supported source files and have `horizon` newer commits after them."""
    history = git(repo, "rev-list", "--first-parent", "--no-merges", "HEAD").split()
    picked = []
    for i in range(horizon, len(history)):
        sha = history[i]
        if not git(repo, "rev-parse", "--verify", "-q", f"{sha}^", check=False).strip():
            continue  # shallow boundary, no parent
        names = git(repo, "diff", "--name-only", f"{sha}^", sha).split()
        source = [n for n in names if bodha.language(n)]
        if 1 <= len(source) <= MAX_FILES_PER_COMMIT:
            picked.append((sha, history[i - horizon]))
        if len(picked) == per_repo:
            break
    return picked


# ------------------------------------------------------------ ground truth: imports

def py_truth(repo, files, tracked):
    tracked = set(tracked)
    roots = [r for r in ("", "src") if r == "" or os.path.isdir(os.path.join(repo, r))]

    def module_file(base, dotted):
        stem = "/".join(p for p in [base] + dotted.split(".") if p)
        for cand in (stem + ".py", stem + "/__init__.py"):
            if cand in tracked:
                return cand
        return None

    out = {}
    for path in files:
        try:
            tree = ast.parse(open(os.path.join(repo, path), encoding="utf-8", errors="replace").read())
        except (SyntaxError, ValueError, OSError):
            out[path] = set()
            continue
        found = set()
        here = str(PurePosixPath(path).parent)
        here = "" if here == "." else here
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for root in roots:
                        hit = module_file(root, alias.name)
                        if hit:
                            found.add(hit)
                            break
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = PurePosixPath(here)
                    for _ in range(node.level - 1):
                        base = base.parent
                    base = "" if str(base) == "." else str(base)
                    bases = [base]
                else:
                    bases = roots
                for base in bases:
                    hit = module_file(base, node.module) if node.module else None
                    if hit:
                        found.add(hit)
                    subs = [module_file(base, f"{node.module}.{a.name}" if node.module else a.name)
                            for a in node.names]
                    found.update(s for s in subs if s)
                    if hit or any(subs):
                        break
        found.discard(path)
        out[path] = found
    return out


def go_truth(repo, files, tracked):
    tool = os.path.join(HERE, "goimports")
    raw = subprocess.run(["go", "run", "."], cwd=tool, input="\n".join(os.path.join(repo, f) for f in files),
                         capture_output=True, text=True, check=True).stdout
    parsed = {os.path.relpath(k, repo): v for k, v in json.loads(raw).items()}
    module = None
    gomod = os.path.join(repo, "go.mod")
    if os.path.isfile(gomod):
        for line in open(gomod):
            if line.startswith("module "):
                module = line.split()[1]
    dirs = {}
    for p in tracked:
        if p.endswith(".go") and not p.endswith("_test.go"):
            dirs.setdefault(str(PurePosixPath(p).parent), []).append(p)
    out = {}
    for path in files:
        found = set()
        for spec in parsed.get(path, []):
            if module and (spec == module or spec.startswith(module + "/")):
                found.update(dirs.get(spec[len(module):].lstrip("/") or ".", []))
        found.discard(path)
        out[path] = found
    return out


def js_truth(repo, files, tracked):
    tracked = set(tracked)
    raw = subprocess.run(["node", os.path.join(HERE, "jsimports.js")],
                         input="\n".join(os.path.join(repo, f) for f in files),
                         capture_output=True, text=True, check=True).stdout
    parsed = {os.path.relpath(k, repo): v for k, v in json.loads(raw).items()}
    exts = bodha.JS_EXTENSIONS
    out = {}
    for path in files:
        found = set()
        here = PurePosixPath(path).parent
        for spec in parsed.get(path, []):
            if not spec.startswith("."):
                continue
            target = os.path.normpath(str(here / spec))
            cands = [target] + [target + e for e in exts] + [f"{target}/index{e}" for e in exts]
            if target.endswith(".js"):
                cands += [target[:-3] + e for e in (".ts", ".tsx")]
            hit = next((c for c in cands if c in tracked), None)
            if hit:
                found.add(hit)
        found.discard(path)
        out[path] = found
    return out


TRUTH = {"python": py_truth, "go": go_truth, "js": js_truth}


def truth_edges(repo, changed, tracked):
    """Ground-truth (src, dst) links that touch a changed file."""
    edges = set()
    for lang, fn in TRUTH.items():
        lang_files = [p for p in tracked if bodha.language(p) == lang]
        if not lang_files:
            continue
        imports = fn(repo, lang_files, tracked)
        for src, dsts in imports.items():
            for dst in dsts:
                if src in changed or dst in changed:
                    edges.add((src, dst))
    return edges


# ------------------------------------------------------------ experiment 1

def links_experiment(repo, sha):
    git(repo, "checkout", "-q", "--force", sha)
    start = time.perf_counter()
    result = bodha.facts(repo, base=f"{sha}^")
    seconds = time.perf_counter() - start
    changed = {f["path"] for f in result["files"] if f["status"] != "deleted" and f["language"]}
    tracked = [p for p in git(repo, "ls-files").splitlines() if bodha.language(p)]
    ours = set()
    for f in result["files"]:
        for dst in f["uses"]:
            ours.add((f["path"], dst))
        for src in f["used_by"]:
            ours.add((src, f["path"]))
    truth = truth_edges(repo, changed, tracked)
    return {"seconds": seconds, "ours": len(ours), "truth": len(truth), "both": len(ours & truth),
            "missed": sorted(map(list, truth - ours))[:5], "extra": sorted(map(list, ours - truth))[:5]}


# ------------------------------------------------------------ experiment 2

def show_lines(repo, ref, path):
    out = subprocess.run(["git", "-C", repo, "show", f"{ref}:{path}"], capture_output=True)
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", errors="replace").splitlines()


def blame_truth(repo, sha, later, path, s, e):
    """git blame --reverse follows each line of `sha` forward and names the last commit it survived to."""
    out = git(repo, "blame", "--reverse", "--porcelain", f"-L{s},{e}", f"{sha}..{later}", "--", path, check=False)
    last = [line.split()[0] for line in out.splitlines()
            if len(line) > 40 and line[40:41] == " " and all(c in "0123456789abcdef" for c in line[:40])]
    if not last:
        return "changed"
    return "unchanged" if all(c == later for c in last) else "changed"


def staleness_experiment(repo, sha, later):
    diff = bodha.parse_diff(git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", "--find-renames", f"{sha}^", sha))
    links = [(p, s, e) for p, f in sorted(diff.items()) if bodha.language(p) for s, e in f["lines"]]
    rows = []
    for path, s, e in links[:MAX_LINKS_PER_COMMIT]:
        before = show_lines(repo, sha, path)
        if before is None or e > len(before):
            continue
        stamp = bodha.fingerprint(before[s - 1:e])
        after = show_lines(repo, later, path)
        size = e - s + 1
        if after is None:
            verdict, truth, plain_same = "missing", "changed", False
        else:
            if e <= len(after) and bodha.fingerprint(after[s - 1:e]) == stamp:
                verdict = "ok"
            else:
                hits = bodha.find_blocks(after, stamp, size)
                verdict = "moved" if len(hits) == 1 else "ambiguous" if hits else "changed"
            plain_same = e <= len(after) and after[s - 1:e] == before[s - 1:e]
            truth = blame_truth(repo, sha, later, path, s, e)
        rows.append({"path": path, "lines": [s, e], "verdict": verdict, "truth": truth, "plain_same": plain_same})
    return rows


# ------------------------------------------------------------ report

def pct(n, d):
    return f"{100 * n / d:.1f}%" if d else "n/a"


def summarize(results):
    lines = ["| Repo | Language | Commits | Link precision | Link recall | Avg. facts time |",
             "|---|---|---|---|---|---|"]
    total = {"ours": 0, "truth": 0, "both": 0}
    for repo, r in results.items():
        o = sum(c["links"]["ours"] for c in r["cases"])
        t = sum(c["links"]["truth"] for c in r["cases"])
        b = sum(c["links"]["both"] for c in r["cases"])
        secs = sum(c["links"]["seconds"] for c in r["cases"]) / max(1, len(r["cases"]))
        total["ours"] += o
        total["truth"] += t
        total["both"] += b
        lines.append(f"| {repo} | {r['language']} | {len(r['cases'])} | {pct(b, o)} | {pct(b, t)} | {secs:.2f}s |")
    lines.append(f"| **All** | | {sum(len(r['cases']) for r in results.values())} | "
                 f"**{pct(total['both'], total['ours'])}** | **{pct(total['both'], total['truth'])}** | |")

    rows = [row for r in results.values() for c in r["cases"] for row in c["staleness"]]
    changed = [x for x in rows if x["truth"] == "changed"]
    unchanged = [x for x in rows if x["truth"] == "unchanged"]

    def share(group, *verdicts):
        return pct(sum(x["verdict"] in verdicts for x in group), len(group))

    plain_wrong = sum(not x["plain_same"] for x in unchanged)
    lines += [
        "",
        f"Out-of-date records: {len(rows)} stamped links, checked again after each repo moved forward.",
        "",
        f"Lines that were edited ({len(changed)} links, per `git blame --reverse`):",
        "",
        "| What Bodha said | Share |",
        "|---|---|",
        f"| Code changed, or file gone | {share(changed, 'changed', 'missing')} |",
        f"| Same text appears several times; fix by hand | {share(changed, 'ambiguous')} |",
        f"| Moved (wrong: it was edited) | {share(changed, 'moved')} |",
        f"| Still fine (wrong: it was edited) | {share(changed, 'ok')} |",
        "",
        f"Lines that were not edited ({len(unchanged)} links):",
        "",
        "| What Bodha said | Share | Plain line link (baseline) |",
        "|---|---|---|",
        f"| Still fine, same place | {share(unchanged, 'ok')} | correct |",
        f"| Moved, with the new line numbers | {share(unchanged, 'moved')} | silently points at other code |",
        f"| Same text appears several times; fix by hand | {share(unchanged, 'ambiguous')} | silently points at other code |",
        f"| Code changed (false alarm) | {share(unchanged, 'changed', 'missing')} | |",
        "",
        f"A plain line link, with no fingerprint, points at different code in {pct(plain_wrong, len(unchanged))} "
        "of untouched cases and never notices edits.",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repos_dir")
    parser.add_argument("--per-repo", type=int, default=15)
    parser.add_argument("--horizon", type=int, default=50)
    parser.add_argument("--out", default=os.path.join(HERE, "results.json"))
    args = parser.parse_args()
    results = {}
    for name in sorted(os.listdir(args.repos_dir)):
        repo = os.path.join(args.repos_dir, name)
        if not os.path.isdir(os.path.join(repo, ".git")):
            continue
        head = git(repo, "rev-parse", "HEAD").strip()
        cases = []
        langs = {}
        try:
            for sha, later in pick_commits(repo, args.per_repo, args.horizon):
                case = {"commit": sha, "later": later}
                case["links"] = links_experiment(repo, sha)
                case["staleness"] = staleness_experiment(repo, sha, later)
                cases.append(case)
                for p in git(repo, "diff", "--name-only", f"{sha}^", sha).split():
                    if bodha.language(p):
                        langs[bodha.language(p)] = langs.get(bodha.language(p), 0) + 1
                print(f"{name} {sha[:8]}: {case['links']['both']}/{case['links']['truth']} links, "
                      f"{len(case['staleness'])} stamped", file=sys.stderr)
        finally:
            git(repo, "checkout", "-q", "--force", head)
        results[name] = {"head": head, "language": max(langs, key=langs.get) if langs else "?", "cases": cases}
    with open(args.out, "w") as fh:
        json.dump(results, fh, indent=1)
    print(summarize(results))


if __name__ == "__main__":
    main()
