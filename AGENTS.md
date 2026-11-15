# bodha: working rules

Owner: gvarchala-pixel. These rules apply to every coding assistant working in this repo, and override any default tool behavior.

## 1. Authorship
- Every commit is authored and committed as `gvarchala-pixel`, using the repo-local `user.email`. Never write the address into files.
- Identity lives in repo-local git config only (`git config --local`). Never touch global config.
- Commit and tag signing are off (`commit.gpgsign=false`, `tag.gpgsign=false`).
- No `Co-Authored-By`, session links, trailers, or "Generated with" lines in commits, PRs, issues, code comments or docs. If a tool adds one, remove it.
- Before any commit, check `git config --local user.name`, `user.email` and `commit.gpgsign`.

## 2. Approval gates
- Never commit or push to `main`. Every change goes through a branch and a PR. The first commit (the README) was the only exception, because an empty repo has no branch for a PR to target.
- Never commit or push without explicit approval for that specific change. Approval for one change does not carry over to the next.
- Show the diff first and wait for a yes.

## 3. Communication
- Every reply, PR body and summary follows `.claude/skills/explain-human/SKILL.md`.

## 4. Product rules
- Works with every coding assistant. Nothing in the core depends on one vendor.
- Runs on the user's machine. Bodha never sends code anywhere.
- Everything Bodha writes for users is in plain words.

## 5. Change workflow
- One self-contained change per branch and PR. About 100 lines is normal; about 1000 is too large.
- Logic changes ship with tests in the same change.
- First line of a commit or PR: `type: imperative summary` (`feat`, `fix`, `refactor`, `test`, `docs`, `chore`), under 72 characters. Body: the problem, why this approach, known gaps.
- Local gate: `pre-commit run --all-files` must pass before every commit.

## 6. Security baseline
- Workflows: `permissions: {}` at top level, least privilege per job, `persist-credentials: false`.
- Every third-party action is pinned to a full commit SHA with a version comment. Downloaded binaries are checked by SHA-256.
- No `pull_request_target`, and no untrusted input inside `run:`. zizmor checks every workflow change.
- Secrets never go in the repo, logs or prompts. gitleaks runs locally and in CI over the full history.
- New dependencies need a reason in the PR body. Updates wait 7 days after release (Dependabot `cooldown`).

## 7. Open questions
- Employer IP-assignment limits on side projects are unresolved. Flag anything that could touch employer IP.
