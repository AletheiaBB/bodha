---
name: bodha
description: Use after finishing a piece of coding work, before committing, or when the user asks what you built, how it works, why something exists, or what could break. Writes a short plain-English record into the repo, with links that are checked against the code, and opens it as a page that walks through how the change works.
---

# bodha

Help the owner understand what you built, well enough to explain it to someone else. They may not read code. They should finish in two minutes and feel less confused than when they started.

## When to use it
- You finished a piece of work and are about to commit or hand it back.
- The user asks what you built, how it works, why something exists, or what could break.

Skip it for typo fixes and formatting-only changes.

## Steps
Run every command from inside the user's repo. `<skill>` means this skill's folder, wherever it is installed, for example `.claude/skills/bodha` or `~/.claude/skills/bodha`.

1. Get the facts: `python3 <skill>/scripts/bodha.py facts`. Add `--base <branch>` when the work is already committed on a branch. Use only the files, line ranges and links it reports. Never invent structure.
2. Pick one real example that goes through the change, like "buying one apple". Follow it through the code, and run it if you can, so the values you show are real.
3. Write the record to `.bodha/records/YYYY-MM-DD-short-title.md` using the template below.
4. Run `python3 <skill>/scripts/bodha.py stamp <record>`. Then run `python3 <skill>/scripts/bodha.py check <record> --coverage`, adding the same `--base` as in step 1 if you used one. Fix every problem it reports and run `check` again until it prints `ok`. When it says a sentence is too long or a word is hard, say less. Do not split one long sentence into two dull ones.
5. Run `python3 <skill>/scripts/bodha.py show <record>`. It opens the page. Tell the user in one sentence what the change does, and where the page is if it did not open. Do not paste the record into the chat.

## Template

~~~markdown
# <What the user can do now, in under 10 words>

<What they asked for, and what is different now. One or two sentences.>

## How it works, <the example>

1. **<What happens first, in under 10 words>** `<value at this point>`
   - What it does: <One sentence.>
   - Why it's there: <One sentence.>
   - [path:line](/path#Lline)
2. (new) **<What happens next>** `<value>`
   - What it does: <One sentence.>
   - Why it's there: <One sentence.>
   - [path:start-end](/path#Lstart-Lend)

## Why it was built this way

<The one choice worth knowing, and what it saves the user from. Up to three sentences.>

## What could break

<The most likely problem, with real values. Up to three sentences.>

## Can you explain it back?

**<A question someone who understood the page can answer.>**

<The answer, in one or two sentences.>

## Other files that changed

- [path:start-end](/path#Lstart-Lend) <One short sentence.>
~~~

- Use two to six steps, in the order things happen. Not in file order.
- Mark a step `(new)` when this change touched its code. Include one or two older steps so the new ones make sense.
- The value is what the example looks like at that step, such as `$3`. Leave it out when there is nothing real to show.
- Put changed files that no step links, such as tests and docs, under "Other files that changed". Leave that section out when there are none.

## Where the answers come from
- **Why it's there:** the conversation, or your own reason. Write "I chose" when nobody asked for it. If you do not know, write "Reason not recorded." Never guess.
- **What could break:** look at every file in `used_by`, since each relies on code you changed. Then try the new lines with awkward input, such as empty, zero, negative or missing. Only write a problem you confirmed in the code. If you found none, write "Nothing found." and what you tried.

## How to write it
Write the way you would explain it to a friend who does not code.

- Say what happens, not what the code is. "It takes the deal off the price", not "It applies the discount calculation logic".
- Name things the way the user does. Say "the cart", not `CartService`. File names only go in links.
- One idea per sentence, under 20 words. Say it once.
- If you need a technical word, explain it in the same sentence. Usually you can drop it.
- No praise for the code, no sales words, no long dashes.
- Read it back before you finish. If a sentence would make a newcomer stop, rewrite it.

| Instead of | Write |
|---|---|
| Implements validation middleware to ensure request integrity | It turns away orders with no address |
| Refactored the data layer for better separation of concerns | Prices now live in one file, so you change them once |
| Handles edge cases gracefully | If the item has no deal, the price stays the same |

## Keep records true
Records live in the repo, next to the code they explain. When `check` says code changed since a record was written, update that record in the same change, or add a line saying why it no longer applies.
