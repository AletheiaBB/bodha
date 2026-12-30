"""Repos that hold several Go modules or Python projects in subfolders.

Before this, only a go.mod or a package at the repo root (or src/) was found.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402
from test_facts import Repo, write  # noqa: E402

GO = {
    "services/api/go.mod": "module example.com/api\n\ngo 1.22\n",
    "services/api/store/store.go": "package store\n",
    "services/api/main.go": 'package main\n\nimport "example.com/api/store"\n',
    "libs/kit/go.mod": "module example.com/kit\n",
    "libs/kit/kit.go": "package kit\n",
    "services/web/go.mod": "module example.com/web\n",
    "services/web/main.go": 'package main\n\nimport (\n\t"fmt"\n\t"example.com/kit"\n)\n',
}


class MultiModuleTest(unittest.TestCase):
    def uses(self, files, path):
        with Repo() as r:
            r.commit(files)
            write(r.path, path, files[path] + "\n")
            return r.by_path(bodha.facts(r.path))[path]["uses"]

    def test_go_module_in_a_subfolder(self):
        self.assertEqual(self.uses(GO, "services/api/main.go"), ["services/api/store/store.go"])

    def test_go_import_across_modules(self):
        self.assertEqual(self.uses(GO, "services/web/main.go"), ["libs/kit/kit.go"])

    def test_go_longest_module_path_wins(self):
        files = {"go.mod": "module example.com/app\n", "tools/x.go": "package x\n",
                 "nested/go.mod": "module example.com/app/tools\n", "nested/tools.go": "package tools\n",
                 "main.go": 'package main\n\nimport "example.com/app/tools"\n'}
        self.assertEqual(self.uses(files, "main.go"), ["nested/tools.go"])

    def test_go_comment_with_a_bracket_does_not_end_the_import_list(self):
        # Found by the evaluation in flannel-io/flannel, where most imports were missed.
        files = {"go.mod": "module example.com/app\n", "a/a.go": "package a\n", "b/b.go": "package b\n",
                 "old/old.go": "package old\n",
                 "main.go": 'package main\n\nimport (\n\t_ "example.com/app/a"\n\t// needed for its init() to run\n'
                            '\t_ "example.com/app/b"\n\t// _ "example.com/app/old"\n)\n'}
        self.assertEqual(self.uses(files, "main.go"), ["a/a.go", "b/b.go"])

    def test_vendored_go_mod_is_ignored(self):
        files = {"api/go.mod": "module example.com/api\n", "api/main.go": 'package main\n\nimport "other.com/lib"\n',
                 "api/vendor/other.com/lib/go.mod": "module other.com/lib\n",
                 "api/vendor/other.com/lib/lib.go": "package lib\n"}
        self.assertEqual(self.uses(files, "api/main.go"), [])

    def test_python_project_and_src_layout_in_a_subfolder(self):
        files = {"jobs/etl/pyproject.toml": "", "jobs/etl/src/etl/__init__.py": "", "jobs/etl/src/etl/db.py": "",
                 "jobs/etl/src/etl/run.py": "from etl.db import load\n",
                 "jobs/etl/tests/test_run.py": "from etl import db\n"}
        self.assertEqual(self.uses(files, "jobs/etl/src/etl/run.py"), ["jobs/etl/src/etl/db.py"])
        self.assertEqual(self.uses(files, "jobs/etl/tests/test_run.py"),
                         ["jobs/etl/src/etl/__init__.py", "jobs/etl/src/etl/db.py"])

    def test_python_same_package_name_in_two_services_never_mixes(self):
        files = {f"services/{s}/{f}": "" for s in ("a", "b", "c")
                 for f in ("requirements.txt", "app/__init__.py", "app/db.py")}
        files["services/a/app/main.py"] = "from app.db import x\n"
        files["tools/check.py"] = "from app.db import x\n"
        self.assertEqual(self.uses(files, "services/a/app/main.py"), ["services/a/app/db.py"])
        self.assertEqual(self.uses(files, "tools/check.py"), [])  # three candidates: no guess

    def test_python_import_from_the_one_sibling_project_that_has_it(self):
        files = {"libs/common/setup.py": "", "libs/common/common/__init__.py": "", "libs/common/common/log.py": "",
                 "jobs/etl/pyproject.toml": "", "jobs/etl/run.py": "from common.log import get\n"}
        self.assertEqual(self.uses(files, "jobs/etl/run.py"), ["libs/common/common/log.py"])

    @unittest.skipUnless(bodha.STDLIB, "needs Python 3.10+")
    def test_standard_library_wins_over_a_file_with_the_same_name(self):
        files = {"jobs/requirements.txt": "", "jobs/types.py": "", "jobs/run.py": "from types import X\n"}
        self.assertEqual(self.uses(files, "jobs/run.py"), [])


if __name__ == "__main__":
    unittest.main()
