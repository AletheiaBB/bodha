# Bodha

*Bodha* is Sanskrit for understanding.

AI can build you a working app in an afternoon. A week later, can you explain how it works?

Bodha helps you understand what your coding assistant built. After a piece of work, it opens a page that walks you through one real example, step by step.

![A Bodha page. It follows the price of an apple through four steps and marks the new ones in orange.](docs/bodha-page.png)

Click a step to see what it does, why it's there, and the line of code behind it. The page also tells you why it was built that way, what could break, and asks you one question to check that it made sense.

## It tells you when it's out of date

Code changes, and old notes start to lie. Every step on the page remembers the exact lines it describes. When those lines change, the page marks that step as out of date.

We tested this on 18,460 links in real projects. A normal link to a line of code pointed at the wrong code, with no warning, 54% of the time. With Bodha it was about 0.3%. [See how we tested it](eval/results.md).

We have not yet tested whether these pages help people understand their code better. That needs a study with real people.

## Try it

Copy `skills/bodha` into your coding assistant's skills folder. For Claude Code, that's `.claude/skills/bodha` in your project. Then, after a piece of work, ask: "write a bodha record".

It works with any coding assistant that can read a skill file and run Python 3.9 or newer. Everything stays on your computer. The notes are plain text files in your repo, so your team can read them too.

You can also run it yourself:

```bash
python3 .claude/skills/bodha/scripts/bodha.py show .bodha/records/<file>.md   # open the page
python3 .claude/skills/bodha/scripts/bodha.py check .bodha/records/*.md       # are the notes still true?
```

## Status

Early. Expect rough edges.
