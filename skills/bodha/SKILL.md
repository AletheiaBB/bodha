---
name: bodha
description: Use after finishing a piece of coding work, before committing, or when the user asks what you built, why something exists, or how a change fits. Writes a short record into the repo of what changed, where it fits, and why each part exists, with links that are checked against the code.
---

# bodha

Write a record that lets the owner understand what you built, in plain words, weeks from now.

## When to use it
- You finished a piece of work and are about to commit or hand it back.
- The user asks what you built, why something exists, or how a change fits.

Skip it for typo fixes and formatting-only changes.

## Steps
Run every command from inside the user's repo. `<skill>` means this skill's folder, wherever it is installed, for example `.claude/skills/bodha` or `~/.claude/skills/bodha`.

1. Get the facts: `python3 <skill>/scripts/bodha.py facts`. Add `--base <branch>` when the work is already committed on a branch. Use only the files, line ranges and links it reports. Never invent structure.
2. Write the record to `.bodha/records/YYYY-MM-DD-short-title.md` using the template below.
3. Run `python3 <skill>/scripts/bodha.py stamp <record>`. Then run `python3 <skill>/scripts/bodha.py check <record> --coverage`, adding the same `--base` as in step 1 if you used one. Fix every problem it reports and run `check` again until it prints `ok`.
4. Tell the user where the record is and what its title says. Do not paste the whole record into the chat.

## Where the "why" comes from
- The conversation: what the user asked for, what they corrected, and choices you made together.
- Your own reasons for choices you made alone. Write "I chose" for those, so the owner can tell nobody asked for it.
- If you do not know why a part exists, write "Reason not recorded." Never guess.

## Template

~~~markdown
# <What was built, in under 10 words>

## What was asked
<One or two sentences, in the user's own terms.>

## Where it fits
<The mermaid block from `facts`, unchanged.>

## Why each part exists
- [path:start-end](/path#Lstart-Lend) <One sentence: what this part does and why it is needed.>

## Decisions
- <A choice that was made, the option not taken, and why.>

## Check it yourself
- <One thing the owner can run or read to see that it works.>
~~~

## Writing rules
- Use plain words a newcomer understands. Explain a technical term the first time you use it.
- One idea per sentence, under 30 words.
- Order "Why each part exists" the way the work flows, from where a request comes in to what it calls. Not by file name.
- One link per part. Link the smallest range that shows that part.
- No hype words and no long dashes.

## Keep records true
Records live in the repo, next to the code they explain. When `check` says code changed since a record was written, update that record in the same change, or add a line saying why it no longer applies.
