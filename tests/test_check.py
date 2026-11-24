import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402
from test_facts import Repo, write  # noqa: E402

SERVICE = "from app import db\n\ndef run():\n    conn = db.connect()\n    return conn\n"

RECORD = """# Reuse one database connection

## What was asked
Make the service open the database once.

## Why each part exists
- [app/service.py:4-5](/app/service.py#L4-L5) The service keeps the connection it opened, so later steps reuse it.
"""


def read(path):
    with open(path) as fh:
        return fh.read()


class StampAndCheckTest(unittest.TestCase):
    def setUp(self):
        self.ctx = Repo()
        self.r = self.ctx.__enter__()
        self.r.commit({"app/__init__.py": "", "app/db.py": "def connect():\n    return 1\n",
                       "app/service.py": SERVICE})
        self.record = os.path.join(self.r.path, ".bodha", "records", "2026-11-15-reuse.md")
        write(self.r.path, ".bodha/records/2026-11-15-reuse.md", RECORD)

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def test_unstamped_record_fails_then_passes_after_stamp(self):
        self.assertIn("not stamped", " ".join(bodha.check(self.r.path, self.record)))
        self.assertEqual(bodha.stamp(self.r.path, self.record), [])
        self.assertRegex(read(self.record), r'\(/app/service\.py#L4-L5 "h:[0-9a-f]{10}"\)')
        self.assertEqual(bodha.check(self.r.path, self.record), [])

    def test_changed_code_is_reported(self):
        bodha.stamp(self.r.path, self.record)
        write(self.r.path, "app/service.py", SERVICE.replace("return conn", "return conn or None"))
        problems = bodha.check(self.r.path, self.record)
        self.assertEqual(len(problems), 1)
        self.assertIn("code changed since this was written", problems[0])

    def test_moved_code_is_found(self):
        bodha.stamp(self.r.path, self.record)
        write(self.r.path, "app/service.py", "import os\n\n" + SERVICE)
        problems = bodha.check(self.r.path, self.record)
        self.assertEqual(len(problems), 1)
        self.assertIn("code moved to lines 6-7", problems[0])

    def test_repeated_block_is_not_claimed_as_moved(self):
        # Found by the evaluation: a line like `}` appears many times, so "moved" was a guess.
        record = RECORD.replace("L4-L5", "L2-L2").replace("app/service.py:4-5", "app/service.py:2")
        write(self.r.path, ".bodha/records/2026-11-15-reuse.md", record)
        bodha.stamp(self.r.path, self.record)
        write(self.r.path, "app/service.py", "import os\n" + SERVICE.replace("def run", "\ndef run"))
        problems = bodha.check(self.r.path, self.record)
        self.assertIn("same text appears", problems[0])

    def test_link_outside_file_is_reported(self):
        write(self.r.path, ".bodha/records/2026-11-15-reuse.md", RECORD.replace("L4-L5", "L4-L50"))
        problems = bodha.stamp(self.r.path, self.record)
        self.assertIn("outside the file", problems[0])

    def test_missing_file_is_reported(self):
        write(self.r.path, ".bodha/records/2026-11-15-reuse.md", RECORD.replace("/app/service.py", "/app/nope.py"))
        self.assertIn("file not found", " ".join(bodha.check(self.r.path, self.record)))

    def test_long_sentences_and_ai_tells_are_flagged(self):
        long = " ".join(["word"] * 35) + "."
        write(self.r.path, ".bodha/records/2026-11-15-reuse.md",
              RECORD + f"- [app/db.py:1-2](/app/db.py#L1-L2) {long} It is a robust fix.\n")
        bodha.stamp(self.r.path, self.record)
        problems = " ".join(bodha.check(self.r.path, self.record))
        self.assertIn("sentence has 35 words", problems)
        self.assertIn("avoid 'robust'", problems)

    def test_coverage_requires_every_changed_file(self):
        write(self.r.path, "app/service.py", SERVICE + "\nprint('x')\n")
        write(self.r.path, "app/db.py", "def connect():\n    return 2\n")
        bodha.stamp(self.r.path, self.record)
        problems = bodha.check(self.r.path, self.record, coverage=True)
        self.assertEqual(problems, [f"{os.path.relpath(self.record, self.r.path)}: changed file not explained: app/db.py"])


if __name__ == "__main__":
    unittest.main()
