# Bodha

*Bodha* is Sanskrit for understanding.

AI coding assistants can build a working app in an afternoon. The person who asked for it often can't explain how it works.

## The problem

You ask Claude, Codex or Cursor to build something. It writes hundreds of lines across many files. Then it tells you what it did in long, choppy messages that are hard to follow.

A week later something breaks. You don't know where to look, why a file exists, or how the parts connect.

You felt productive, but you no longer understand your own code.

## What Bodha will do

When your coding assistant finishes a piece of work, Bodha writes a short record of it and saves it in your repo:

- a small picture of only what changed, and where it connects to the rest of your code
- one plain sentence for each part, saying why it exists
- a link from each sentence to the exact lines it describes

It works with any coding assistant. It runs on your machine and sends your code nowhere.

## Try it

Copy `skills/bodha` into your coding assistant's skills folder. For Claude Code, that's `.claude/skills/bodha` in your project. Then, after a piece of work, ask: "write a bodha record".

The script it uses needs only Python 3.9 or newer:

```bash
python3 skills/bodha/scripts/bodha.py facts            # what changed, and what it connects to
python3 skills/bodha/scripts/bodha.py check .bodha/records/*.md   # are the records still true?
```

## Status

Early. Expect rough edges.
