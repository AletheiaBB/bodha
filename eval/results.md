# Evaluation

Run on 2026-11-15 against 105 real commits from 7 public repos. Reproduce with `python3 eval/run.py <folder of clones>`. Raw results are in `results.json`.

## What was tested

Bodha makes two claims:

1. **Its picture of how files connect is exact.** It reads imports with simple pattern matching, which is fast and needs nothing installed.
2. **Its records notice when they go out of date.** Every code link carries a fingerprint of the lines it points at.

Each claim is scored against a ground truth that Bodha does not use.

- **Connections:** each language's own parser. That's Python's `ast`, Go's `go/parser` (`goimports/`) and the TypeScript compiler (`jsimports.js`). The score covers every link to or from a changed file.
- **Going out of date:** `git blame --reverse`, git's own tracking of each original line. For each commit, a record links every changed block of lines. The repo then moves 50 commits forward, and `check` runs again.

## The eval set

| Repo | Language | Commit at the time |
|---|---|---|
| [go-chi/chi](https://github.com/go-chi/chi) | Go | c64ed7d6635f |
| [spf13/cobra](https://github.com/spf13/cobra) | Go | adbc8813901b |
| [pallets/click](https://github.com/pallets/click) | Python | e38188e9e205 |
| [encode/httpx](https://github.com/encode/httpx) | Python | b5addb64f016 |
| [Textualize/rich](https://github.com/Textualize/rich) | Python | 3a109ccdffe5 |
| [expressjs/express](https://github.com/expressjs/express) | JavaScript | 43fca52d28a4 |
| [sindresorhus/ky](https://github.com/sindresorhus/ky) | TypeScript | 3541888878c4 |

From each repo: the 15 most recent commits that change 1 to 15 source files and have at least 50 newer commits after them. No hand-picking.

## Results

### 1. Connections between files

| Repo | Language | Commits | Precision | Recall | Time per run |
|---|---|---|---|---|---|
| chi | Go | 15 | 100.0% | 100.0% | 0.01s |
| click | Python | 15 | 98.9% | 100.0% | 0.03s |
| cobra | Go | 15 | 100.0% | 100.0% | 0.02s |
| express | JavaScript | 15 | 100.0% | 100.0% | 0.02s |
| httpx | Python | 15 | 100.0% | 100.0% | 0.02s |
| ky | TypeScript | 15 | 100.0% | 100.0% | 0.02s |
| rich | Python | 15 | 100.0% | 100.0% | 0.04s |
| **All** | | **105** | **99.8%** | **100.0%** | |

Precision is the share of links Bodha drew that are real. Recall is the share of real links Bodha found.

### 2. Noticing out-of-date records

531 stamped links were checked again after 50 more commits.

When the lines **were edited** (82 links):

| What Bodha said | Share |
|---|---|
| Code changed, or file gone | 96.3% |
| Same text appears several times, fix by hand | 1.2% |
| Moved (wrong: it was edited) | 2.4% |
| Still fine (wrong: it was edited) | 0.0% |

When the lines **were not edited** (449 links):

| What Bodha said | Share | A plain line link |
|---|---|---|
| Still fine, same place | 39.4% | correct |
| Moved, with the new line numbers | 50.8% | silently points at other code |
| Same text appears several times, fix by hand | 9.4% | silently points at other code |
| Code changed (false alarm) | 0.4% | |

A plain line link is what snapshot tools leave behind. After 50 commits, it pointed at different code in 60.6% of the cases where nothing was edited, and it never notices edits.

## What the evaluation fixed

The first run found three bugs, now fixed and covered by tests:

- The Python import reader swallowed the line after each `from x import y`, so it missed every other import. Recall on httpx and rich went from 58% to 100%.
- Standard library names such as `types` matched repo files with the same name, so `from types import X` drew a false link.
- A one-line block like `}` was reported as "moved" when it had really been edited, because identical lines exist elsewhere. Now Bodha only says "moved" when the text appears exactly once. Otherwise it asks for a fix by hand. Edited code caught went from 49% to 96%.

## Limits of this evaluation

- For Go and JavaScript, the ground truth uses each language's real parser, but turns import paths into files with the same rules Bodha uses. It tests reading imports, not those rules.
- Only Python, Go, JavaScript and TypeScript were tested.
- It does not measure how good the written "why" is. That needs an AI model to write records and people to judge them. It's the next evaluation to build.
- It does not run competing tools. They need paid AI model calls, and the point here was to measure Bodha's own claims first.
