# First working version of Bodha

## What was asked
Build a tool that helps people understand code their AI assistant wrote. It should work with any assistant and beat existing tools.

## Where it fits
```mermaid
graph LR
  nREADME_md["README.md"]
  nskills_bodha_SKILL_md["skills/bodha/SKILL.md"]
  nskills_bodha_scripts_bodha_py["skills/bodha/scripts/bodha.py"]
  ntests_test_check_py["tests/test_check.py"]
  ntests_test_facts_py["tests/test_facts.py"]
  ntests_test_check_py --> nskills_bodha_scripts_bodha_py
  ntests_test_check_py --> ntests_test_facts_py
  ntests_test_facts_py --> nskills_bodha_scripts_bodha_py
  classDef changed fill:#fde68a,stroke:#b45309,color:#000
  class nREADME_md,nskills_bodha_SKILL_md,nskills_bodha_scripts_bodha_py,ntests_test_check_py,ntests_test_facts_py changed
```

## Why each part exists
- [skills/bodha/SKILL.md:16-20](/skills/bodha/SKILL.md#L16-L20 "h:adfb175e83") These steps tell any coding assistant how to write a record. The skill is one file, so it installs anywhere.
- [skills/bodha/scripts/bodha.py:264-306](/skills/bodha/scripts/bodha.py#L264-L306 "h:90a12b03bc") This gathers the exact facts about a change. The assistant writes reasons around facts instead of guessing the structure.
- [skills/bodha/scripts/bodha.py:63-90](/skills/bodha/scripts/bodha.py#L63-L90 "h:2bd77501b0") This reads git's list of changes and turns it into exact line ranges for each file.
- [skills/bodha/scripts/bodha.py:141-239](/skills/bodha/scripts/bodha.py#L141-L239 "h:9eec8e1f93") This finds which files use each other in Python, JavaScript and Go. It draws only the files near the change, so the picture stays small.
- [skills/bodha/scripts/bodha.py:368-392](/skills/bodha/scripts/bodha.py#L368-L392 "h:3cddeef511") Stamping saves a short fingerprint of the lines each link points to.
- [skills/bodha/scripts/bodha.py:402-445](/skills/bodha/scripts/bodha.py#L402-L445 "h:2a4e721c8b") Checking compares those fingerprints with the code today. It says when code moved or changed, so an old record never quietly lies. When the same text appears several times, it asks you to fix the link by hand instead of guessing.
- [tests/test_facts.py:70-162](/tests/test_facts.py#L70-L162 "h:c7757833d3") These tests build small throwaway repos and confirm the facts are right for each language.
- [tests/test_check.py:27-95](/tests/test_check.py#L27-L95 "h:252a1750b9") These tests change code after a record is written and confirm the checker notices.
- [README.md:25-35](/README.md#L25-L35 "h:c7a459e667") This tells a new visitor how to try it in one step.

## Decisions
- I chose plain Python with no extra packages, so nobody has to install anything to try it.
- Records live inside the repo, unlike explain-diff-html, which saves them elsewhere on purpose. Keeping them next to the code is what lets the checker catch outdated ones.
- The script never calls an AI model. Your assistant already has one, and this keeps Bodha free and private.

## Check it yourself
- Run `python3 skills/bodha/scripts/bodha.py check .bodha/records/*.md`. It should print `ok`. Then edit a linked line and run it again.
