# Notes now open as a page you can click through

The old notes were hard to follow. Bodha now shows them as a page that walks through one real example.

## How it works, opening the notes on a shop sale

1. (new) **Your assistant writes a short note** `4 steps`
   - What it does: It follows one real example through the code and describes each step.
   - Why it's there: You asked for something that helps people understand, not a list of files.
   - [skills/bodha/SKILL.md:25-59](/skills/bodha/SKILL.md#L25-L59 "h:bf3c410300")
2. (new) **Bodha turns down hard English** `"say 'ensure' in simpler words"`
   - What it does: It points at long sentences and stiff words until the assistant rewrites them.
   - Why it's there: You asked for plain words that never leave a reader more confused.
   - [skills/bodha/scripts/bodha.py:599-637](/skills/bodha/scripts/bodha.py#L599-L637 "h:5d4e4ee69c")
3. (new) **It checks each step against the code** `4 of 4 match`
   - What it does: It compares the lines each step describes with the code as it is now.
   - Why it's there: A page that looks nice but is wrong would mislead you.
   - [skills/bodha/scripts/bodha.py:640-653](/skills/bodha/scripts/bodha.py#L640-L653 "h:d5ffa5dcdf")
4. (new) **It builds the page and opens it** `your browser`
   - What it does: It puts the steps, the code and the question on one page.
   - Why it's there: Clicking through steps is easier than reading a long file.
   - [skills/bodha/scripts/record_page.py:75-122](/skills/bodha/scripts/record_page.py#L75-L122 "h:c97b3e5315")

## Why it was built this way

The notes stay as plain text in your repo, so any assistant can read them. The page is made fresh each time you open it. That way it always shows today's code.

## What could break

Notes written before this change have no steps, so they can't open as a page. The checker also only knows some hard words. A confusing sentence made of simple words will still get through.

## Can you explain it back?

**The code changes after a note is written. What do you see when you open the page?**

The step that no longer matches is marked "Out of date".

## Other files that changed

- [skills/bodha/scripts/page.html:1-58](/skills/bodha/scripts/page.html#L1-L58 "h:f18a686f76") This is how the page looks.
- [tests/test_page.py:1-114](/tests/test_page.py#L1-L114 "h:24b559d5be") These tests cover the page and the plain English rules.
- [README.md:5-32](/README.md#L5-L32 "h:e305b8c0cc") The front page now shows a picture of a Bodha page.
- [tests/test_e2e_findings.py:86-89](/tests/test_e2e_findings.py#L86-L89 "h:85420a107a") New files inside a committed skill folder now count as real work.
