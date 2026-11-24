#!/usr/bin/env python3
"""Build the evaluation set: a broad sample of GitHub repos plus repos with AI-written commits.

    python3 eval/sample.py [--seed 7] [--per-cell 3] [--ai-repos 40] > eval/dataset.json

Two groups, both drawn with GitHub's search API through the `gh` CLI:

- broad: for each language (Python, JavaScript, TypeScript, Go) and each
  popularity band (10-100, 100-1k, 1k-10k, 10k+ stars), a seeded random
  pick of repos pushed since 2026-09-01. No forks, no archived repos.
- ai: repos whose recent commits say "Co-Authored-By: Claude", the line
  Claude Code adds to commits it writes. The evaluation later tests only
  those AI-written commits from these repos.

The output lists every repo with its group, language and star count, so
anyone can re-clone the same set.
"""

import argparse
import json
import random
import subprocess
import sys
import time

LANGUAGES = ["python", "javascript", "typescript", "go"]
BANDS = ["10..100", "100..1000", "1000..10000", ">10000"]
SUPPORTED = {"Python", "JavaScript", "TypeScript", "Go"}
AI_WINDOWS = ["2026-09-01..2026-09-20", "2026-09-21..2026-10-10", "2026-10-11..2026-10-31",
              "2026-11-01..2026-11-15", "2026-11-16..2026-11-24"]
MAX_SIZE_KB = 300_000


def search(kind, query, page=1, per_page=30):
    for attempt in range(5):
        out = subprocess.run(["gh", "api", "-X", "GET", f"search/{kind}", "-f", f"q={query}",
                              "-f", f"per_page={per_page}", "-f", f"page={page}"],
                             capture_output=True, text=True)
        time.sleep(2.2)  # search allows 30 requests a minute
        if out.returncode == 0:
            return json.loads(out.stdout)["items"]
        time.sleep(20 * (attempt + 1))
    raise SystemExit(f"search failed: {query}: {out.stderr.strip()}")


def broad(rng, per_cell):
    picked = []
    for lang in LANGUAGES:
        for band in BANDS:
            query = f"language:{lang} stars:{band} pushed:>2026-09-01 fork:false archived:false size:<{MAX_SIZE_KB}"
            items = search("repositories", query, page=rng.randint(1, 5))
            for item in rng.sample(items, min(per_cell, len(items))):
                picked.append({"repo": item["full_name"], "group": "broad", "language": item["language"],
                               "stars": item["stargazers_count"], "band": band})
            print(f"broad {lang} {band}: {len(items)} found", file=sys.stderr)
    return picked


def ai(rng, want, seen):
    candidates = []
    for window in AI_WINDOWS:
        for page in (1, 2):
            items = search("commits", f'"Co-Authored-By: Claude" committer-date:{window}', page=page, per_page=50)
            candidates += [i["repository"]["full_name"] for i in items]
    rng.shuffle(candidates)
    picked = []
    for name in dict.fromkeys(candidates):
        if name in seen:
            continue
        info = search("repositories", f"repo:{name}", per_page=1)
        if not info:
            continue
        info = info[0]
        if info["language"] in SUPPORTED and not info["fork"] and info["size"] < MAX_SIZE_KB:
            picked.append({"repo": name, "group": "ai", "language": info["language"],
                           "stars": info["stargazers_count"], "band": None})
            print(f"ai {name} {info['language']}", file=sys.stderr)
        if len(picked) == want:
            break
    return picked


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--per-cell", type=int, default=3)
    parser.add_argument("--ai-repos", type=int, default=40)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    repos = broad(rng, args.per_cell)
    repos += ai(rng, args.ai_repos, {r["repo"] for r in repos})
    json.dump({"seed": args.seed, "drawn": time.strftime("%Y-%m-%d"), "repos": repos}, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
