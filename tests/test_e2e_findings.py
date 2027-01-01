"""Regression tests for problems found by end-to-end runs on 2026-11-24."""
import io
import os
import shutil
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402
from test_facts import Repo, sh, write  # noqa: E402

SKILL_DIR = os.path.join(os.path.dirname(__file__), "..", "skills", "bodha")


class DiffEdgeCasesTest(unittest.TestCase):
    def test_pure_rename_and_spaces_in_names(self):
        with Repo() as r:
            r.commit({"shop/tax.py": "x = 1\n"})
            sh(r.path, "mv", "shop/tax.py", "shop/sales tax.py")
            files = r.by_path(bodha.facts(r.path))
            self.assertEqual(files["shop/sales tax.py"]["status"], "renamed")
            self.assertEqual(files["shop/sales tax.py"]["old_path"], "shop/tax.py")

    def test_edited_file_with_spaces_gets_line_ranges(self):
        with Repo() as r:
            r.commit({"my app/run.py": "a = 1\n"})
            write(r.path, "my app/run.py", "a = 1\nb = 2\n")
            self.assertEqual(r.by_path(bodha.facts(r.path))["my app/run.py"]["lines"], [[2, 2]])

    def test_binary_files_have_no_line_ranges(self):
        with Repo() as r:
            r.commit({"README.md": "hi\n"})
            with open(os.path.join(r.path, "logo.png"), "wb") as fh:
                fh.write(b"\x89PNG\x00\x01")
            files = r.by_path(bodha.facts(r.path))
            self.assertEqual(files["logo.png"]["lines"], [])
            self.assertTrue(files["logo.png"]["binary"])
            sh(r.path, "add", "logo.png")
            sh(r.path, "commit", "-q", "-m", "logo")
            with open(os.path.join(r.path, "logo.png"), "wb") as fh:
                fh.write(b"\x89PNG\x00\x02")
            files = r.by_path(bodha.facts(r.path))
            self.assertEqual(files["logo.png"]["status"], "modified")
            self.assertTrue(files["logo.png"]["binary"])

    def test_non_utf8_text_does_not_crash(self):
        with Repo() as r:
            r.commit({"a.py": "x = 1\n"})
            with open(os.path.join(r.path, "a.py"), "wb") as fh:
                fh.write(b'x = "\xff\xfe"\n')
            sh(r.path, "add", "a.py")
            self.assertEqual(r.by_path(bodha.facts(r.path))["a.py"]["lines"], [[1, 1]])

    def test_repo_with_no_commits(self):
        with Repo() as r:
            write(r.path, "a.py", "x = 1\n")
            result = bodha.facts(r.path)
            self.assertIsNone(result["head"])
            self.assertEqual(r.by_path(result)["a.py"]["lines"], [[1, 1]])

    def test_unknown_base_gives_a_plain_message(self):
        with Repo() as r:
            r.commit({"a.py": "x = 1\n"})
            with self.assertRaises(SystemExit) as err:
                bodha.facts(r.path, base="nope")
            self.assertIn("--base 'nope' is not a branch", str(err.exception))


class OwnFilesTest(unittest.TestCase):
    def test_records_and_a_fresh_skill_copy_are_not_part_of_the_change(self):
        with Repo() as r:
            r.commit({"a.py": "x = 1\n"})
            installed = os.path.join(r.path, ".claude", "skills", "bodha")
            shutil.copytree(SKILL_DIR, installed)
            write(r.path, ".bodha/records/2026-11-24-x.md", "# x\n")
            write(r.path, "a.py", "x = 2\n")
            sys.path.insert(0, os.path.join(installed, "scripts"))
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("installed_bodha", os.path.join(installed, "scripts", "bodha.py"))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                paths = [f["path"] for f in mod.facts(r.path)["files"]]
                sh(r.path, "add", ".claude")
                sh(r.path, "commit", "-q", "-m", "add the skill")
                write(r.path, ".claude/skills/bodha/new.py", "y = 1\n")
                later = [f["path"] for f in mod.facts(r.path)["files"]]
            finally:
                sys.path.pop(0)
            self.assertEqual(paths, ["a.py"])
            self.assertEqual(later, [".claude/skills/bodha/new.py", "a.py"])  # committed skill: real work

    def test_missing_record_gives_a_plain_message(self):
        with Repo() as r:
            r.commit({"a.py": "x = 1\n"})
            cwd = os.getcwd()
            os.chdir(r.path)
            try:
                with self.assertRaises(SystemExit) as err, redirect_stdout(io.StringIO()):
                    bodha.main(["check", "nope.md"])
            finally:
                os.chdir(cwd)
            self.assertEqual(str(err.exception), "bodha: record not found: nope.md")


if __name__ == "__main__":
    unittest.main()
