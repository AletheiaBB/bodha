# Evaluation

774 real commits from 88 GitHub repos, run on 2026-12-30. Numbers in brackets are 95% confidence intervals from a bootstrap over repos.

Reproduce: clone each repo in `dataset.json`, then run `python3 eval/run.py eval/dataset.json <clones>` and `python3 eval/report.py`. It needs Go, Node with `typescript`, and Python with `jedi`. `results.json` holds the compact results, including each repo's commit at the time.

## Sample

| Group | Repos | Commits | How chosen |
|---|---|---|---|
| Broad sample | 48 | 461 | Random picks from GitHub search across Python, JavaScript, TypeScript and Go, and four popularity bands (10 to 10k+ stars) |
| AI-written commits | 36 | 313 | Repos with commits marked "Co-Authored-By: Claude"; only those commits were tested |

Bot commits (Dependabot, Renovate) and vendored or generated files were excluded.

## 1. File connections

Bodha's links between files, compared with each language's own tools: [Jedi](https://github.com/davidhalter/jedi) for Python, Go's parser with `go list` in every module, and the TypeScript compiler's resolver with each folder's tsconfig.

| Slice | Precision | Recall | F1 |
|---|---|---|---|
| **All** | **99.1% (98.6-99.6)** | **99.5% (98.5-99.9)** | **99.3% (98.7-99.7)** |
| Broad sample | 99.1% (98.7-99.7) | 99.4% (97.5-100.0) | 99.2% (98.3-99.7) |
| AI-written commits | 99.2% (97.8-99.9) | 99.6% (99.0-100.0) | 99.4% (98.4-99.9) |
| Python | 96.6% (93.3-98.4) | 96.7% (91.0-99.5) | 96.6% (93.2-98.5) |
| JavaScript / TypeScript | 99.7% (99.4-99.9) | 99.9% (99.6-100.0) | 99.8% (99.5-99.9) |
| Go | 99.5% (99.1-100.0) | 100.0% (100.0-100.0) | 99.7% (99.5-100.0) |

Python is the weakest. The main disagreements are imports that pass through another file first (Jedi follows them to the end, Bodha links the file that is named) and scripts that change Python's import path while running.

## 2. Out-of-date links

Each commit's changed lines (and, for Python, each enclosing function) were linked and stamped, then checked 10, 50 and 200 commits later. A link counts as stale when `git blame --reverse` shows any of its lines was edited or deleted.

| Commits later | Links | Stale | Precision | Recall | F1 | False-positive rate |
|---|---|---|---|---|---|---|
| 10 | 7,423 | 988 | 83.0% (77.7-88.0) | 98.9% (97.9-99.7) | 90.3% (86.9-93.3) | 3.1% (2.2-4.1) |
| 50 | 6,644 | 1,889 | 86.6% (82.0-90.7) | 98.8% (98.1-99.4) | 92.3% (89.6-94.6) | 6.1% (4.4-7.9) |
| 200 | 4,393 | 1,885 | 90.5% (86.0-94.2) | 99.3% (98.6-99.7) | 94.7% (92.1-96.7) | 7.9% (5.7-10.2) |
| **All** | **18,460** | **4,762** | **87.3% (83.7-90.7)** | **99.0% (98.5-99.4)** | **92.8% (90.6-94.7)** | **5.0% (3.8-6.3)** |

Of the 686 false positives, 381 (2.8% of unedited links) are "the same text appears several times, fix this link by hand"; the link really does point at the wrong lines there. The other 305 (2.2%) are false alarms.

| | Silent failures |
|---|---|
| Bodha | 0.3% (0.2-0.4) |
| Plain line link, no fingerprint | 54.2% (48.5-59.8) |

A silent failure is a link that points at edited or different code with no warning.

## 3. Reliability and speed

| Measure | Value |
|---|---|
| Crashes | 0 of 774 runs (95% CI 0.0-0.5%) |
| Time per `facts` run | median 0.05s, p95 0.65s, max 2.28s |
| Repo size | median 192 source files, max 7,046 |

## 4. Language coverage

Of all source lines changed in each repo's last 100 commits, 94.9% (broad sample) and 97.5% (AI-written commits) are in languages Bodha reads. The repos were sampled by those four languages, so this is an upper bound for GitHub as a whole.

## What evaluation changed

- **Correction, 2026-12-30.** Scores published earlier that day were too high for repos that keep several projects in subfolders. Bodha looked for `go.mod` and Python packages only at the top of a repo (or in `src/`), and the answer key did too, so the misses were not counted. Checked properly, Bodha found 56.5% of Python links in 13 such repos and 83.7% of Go links in 7. The lookup and the answer key are both fixed, and the table above is the full rerun on the same commits.
- That rerun found that a `)` inside a comment cut a Go import list short. In one repo it hid 175 of 581 links. Fixed.
- On 2026-11-24, an earlier run on these 88 repos found 72.4% recall on JavaScript and TypeScript (78.6% on AI-written commits). Bodha did not follow tsconfig/jsconfig path aliases such as `@/lib/db`. It does now.
- A first, smaller evaluation (7 hand-picked repos) found three bugs in Python imports and moved-code detection.

## Limits

- This measures whether Bodha's facts and staleness checks are correct. It does not measure whether records help people understand code; that needs a study with people.
- Only Python, JavaScript, TypeScript and Go are read. Other languages get line ranges but no connections.
- If a repo holds its own copy of a published package, Bodha links to that copy, even when the code would use the installed one.
- Workspace packages imported by name (for example `@acme/ui` through `package.json`) are not resolved.
