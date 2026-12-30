# Evaluation

774 real commits from 88 GitHub repos, run on 2026-12-30. Numbers in brackets are 95% confidence intervals from a bootstrap over repos.

Reproduce: clone each repo in `dataset.json`, then run `python3 eval/run.py eval/dataset.json <clones>` and `python3 eval/report.py`. `results.json` holds the compact results, including each repo's commit at the time.

> **Correction, 2026-12-30.** The connection scores in section 1 are too high for repos that keep several projects in subfolders. Bodha only looked for `go.mod` and Python packages at the top of a repo (or in `src/`), and the answer key made the same assumption, so the misses were not counted. The lookup is fixed. A separate check on the public repos in this sample that have such subfolders gave:
>
> | Real links found | Before | After | Answer key |
> |---|---|---|---|
> | Python, 13 repos, up to 120 files each | 56.5% (1,900 of 3,364) | 98.3% (3,307 of 3,364) | [Jedi](https://github.com/davidhalter/jedi), which shares no code with Bodha |
> | Go, 7 repos, every file | 83.7% (92,343 of 110,342) | 100.0% (110,341 of 110,342) | `go list` run in every module |
>
> Several repos scored 0% before. Section 1 will be replaced by a full rerun with the corrected answer key. Sections 2 to 4 do not depend on this lookup.

## Sample

| Group | Repos | Commits | How chosen |
|---|---|---|---|
| Broad sample | 48 | 461 | Random picks from GitHub search across Python, JavaScript, TypeScript and Go, and four popularity bands (10 to 10k+ stars) |
| AI-written commits | 36 | 313 | Repos with commits marked "Co-Authored-By: Claude"; only those commits were tested |

Bot commits (Dependabot, Renovate) and vendored or generated files were excluded.

## 1. File connections (overstated, see the correction above)

Bodha's links between files, compared with each language's own tools: Python's `ast`, Go's parser with `go list`, and the TypeScript compiler's resolver with each folder's tsconfig.

| Slice | Precision | Recall | F1 |
|---|---|---|---|
| **All** | **99.5% (99.2-99.9)** | **99.5% (98.0-100.0)** | **99.5% (98.8-99.9)** |
| Broad sample | 99.3% (99.0-99.9) | 99.2% (96.2-100.0) | 99.3% (97.9-99.9) |
| AI-written commits | 99.9% (99.5-100.0) | 99.9% (99.5-100.0) | 99.9% (99.5-100.0) |
| Python | 99.6% (98.7-100.0) | 99.8% (99.0-100.0) | 99.7% (99.1-100.0) |
| JavaScript / TypeScript | 99.7% (99.4-99.9) | 99.9% (99.6-100.0) | 99.8% (99.5-99.9) |
| Go | 99.4% (99.0-100.0) | 99.2% (94.6-100.0) | 99.3% (97.2-100.0) |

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
| Time per `facts` run | median 0.05s, p95 0.56s, max 2.60s |
| Repo size | median 192 source files, max 7,046 |

## 4. Language coverage

Of all source lines changed in each repo's last 100 commits, 94.9% (broad sample) and 97.5% (AI-written commits) are in languages Bodha reads. The repos were sampled by those four languages, so this is an upper bound for GitHub as a whole.

## What evaluation changed

- On 2026-11-24, an earlier run on these 88 repos found 72.4% recall on JavaScript and TypeScript (78.6% on AI-written commits). Bodha did not follow tsconfig/jsconfig path aliases such as `@/lib/db`. It does now.
- A first, smaller evaluation (7 hand-picked repos) found three bugs in Python imports and moved-code detection.

## Limits

- This measures whether Bodha's facts and staleness checks are correct. It does not measure whether records help people understand code; that needs a study with people.
- Only Python, JavaScript, TypeScript and Go are read. Other languages get line ranges but no connections.
- Workspace packages imported by name (for example `@acme/ui` through `package.json`) are not resolved.
