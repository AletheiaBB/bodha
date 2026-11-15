import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402


def sh(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


def write(repo, path, text):
    full = os.path.join(repo, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as fh:
        fh.write(text)


class Repo:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = self.tmp.name
        sh(self.path, "init", "-q", "-b", "main")
        sh(self.path, "config", "user.name", "test")
        sh(self.path, "config", "user.email", "test@example.com")
        sh(self.path, "config", "commit.gpgsign", "false")
        return self

    def __exit__(self, *exc):
        self.tmp.cleanup()

    def commit(self, files, message="c"):
        for path, text in files.items():
            write(self.path, path, text)
        sh(self.path, "add", "-A")
        sh(self.path, "commit", "-q", "-m", message)

    def by_path(self, result):
        return {f["path"]: f for f in result["files"]}


class ParseDiffTest(unittest.TestCase):
    def test_line_ranges_and_statuses(self):
        diff = "\n".join([
            "diff --git a/a.py b/a.py",
            "--- a/a.py",
            "+++ b/a.py",
            "@@ -3,0 +4,2 @@",
            "@@ -10 +12 @@",
            "@@ -20,3 +23,0 @@",
            "diff --git a/new.py b/new.py",
            "--- /dev/null",
            "+++ b/new.py",
            "@@ -0,0 +1,5 @@",
            "diff --git a/old.py b/old.py",
            "--- a/old.py",
            "+++ /dev/null",
            "@@ -1,4 +0,0 @@",
        ])
        files = bodha.parse_diff(diff)
        self.assertEqual(files["a.py"], {"status": "modified", "old_path": None, "lines": [[4, 5], [12, 12]]})
        self.assertEqual(files["new.py"]["status"], "added")
        self.assertEqual(files["new.py"]["lines"], [[1, 5]])
        self.assertEqual(files["old.py"], {"status": "deleted", "old_path": None, "lines": []})


class FactsTest(unittest.TestCase):
    def test_python_change_shows_lines_and_neighbors(self):
        with Repo() as r:
            r.commit({
                "app/__init__.py": "",
                "app/db.py": "def connect():\n    return 1\n",
                "app/service.py": "from app import db\n\ndef run():\n    return db.connect()\n",
                "app/cli.py": "from .service import run\n\nrun()\n",
            })
            write(r.path, "app/service.py",
                  "from app import db\n\ndef run():\n    conn = db.connect()\n    return conn\n")
            result = bodha.facts(r.path)
            files = r.by_path(result)
            self.assertEqual(list(files), ["app/service.py"])
            svc = files["app/service.py"]
            self.assertEqual(svc["lines"], [[4, 5]])
            self.assertEqual(svc["uses"], ["app/__init__.py", "app/db.py"])
            self.assertEqual(svc["used_by"], ["app/cli.py"])
            self.assertIn(["app/cli.py", "app/service.py"], result["edges"])
            self.assertIn("class napp_service_py changed", result["mermaid"])

    def test_consecutive_from_imports_are_all_read(self):
        # Found by the evaluation: the reader used to swallow the next line.
        with Repo() as r:
            r.commit({"pkg/__init__.py": "from ._a import *\nfrom ._b import *\nfrom ._c import *\n",
                      "pkg/_a.py": "", "pkg/_b.py": "", "pkg/_c.py": ""})
            write(r.path, "pkg/__init__.py", "from ._a import *\nfrom ._b import *\nfrom ._c import *\nx = 1\n")
            init = r.by_path(bodha.facts(r.path))["pkg/__init__.py"]
            self.assertEqual(init["uses"], ["pkg/_a.py", "pkg/_b.py", "pkg/_c.py"])

    def test_standard_library_names_do_not_match_repo_files(self):
        # Found by the evaluation: `from types import X` used to link to src/click/types.py.
        with Repo() as r:
            r.commit({"src/pkg/__init__.py": "", "src/pkg/types.py": "",
                      "src/pkg/core.py": "from types import TracebackType\nfrom pkg import types\n"})
            write(r.path, "src/pkg/core.py", "from types import TracebackType\nfrom pkg import types\nx = 1\n")
            core = r.by_path(bodha.facts(r.path))["src/pkg/core.py"]
            self.assertEqual(core["uses"], ["src/pkg/__init__.py", "src/pkg/types.py"])

    def test_untracked_file_counts_as_added(self):
        with Repo() as r:
            r.commit({"README.md": "hi\n"})
            write(r.path, "src/util.ts", "export const a = 1;\nexport const b = 2;\n")
            files = r.by_path(bodha.facts(r.path))
            self.assertEqual(files["src/util.ts"]["status"], "added")
            self.assertEqual(files["src/util.ts"]["lines"], [[1, 2]])

    def test_js_relative_imports_resolve_extensions_and_index(self):
        with Repo() as r:
            r.commit({
                "src/api/index.ts": "export function get() {}\n",
                "src/lib.js": "module.exports = {};\n",
                "src/main.ts": "import { get } from './api';\nconst lib = require('./lib');\nimport React from 'react';\n",
            })
            write(r.path, "src/main.ts",
                  "import { get } from './api';\nconst lib = require('./lib');\nimport React from 'react';\nget();\n")
            main = r.by_path(bodha.facts(r.path))["src/main.ts"]
            self.assertEqual(main["uses"], ["src/api/index.ts", "src/lib.js"])

    def test_go_imports_resolve_through_go_mod(self):
        with Repo() as r:
            r.commit({
                "go.mod": "module example.com/shop\n\ngo 1.22\n",
                "store/store.go": "package store\n\nfunc Get() int { return 1 }\n",
                "cmd/shop/main.go": 'package main\n\nimport (\n\t"fmt"\n\t"example.com/shop/store"\n)\n\nfunc main() { fmt.Println(store.Get()) }\n',
            })
            write(r.path, "store/store.go", "package store\n\nfunc Get() int { return 2 }\n")
            store = r.by_path(bodha.facts(r.path))["store/store.go"]
            self.assertEqual(store["lines"], [[3, 3]])
            self.assertEqual(store["used_by"], ["cmd/shop/main.go"])

    def test_base_ref_compares_committed_work(self):
        with Repo() as r:
            r.commit({"a.py": "x = 1\n"})
            sh(r.path, "checkout", "-q", "-b", "feature")
            r.commit({"a.py": "x = 1\ny = 2\n", "b.py": "import a\n"})
            result = bodha.facts(r.path, base="main")
            files = r.by_path(result)
            self.assertEqual(files["a.py"]["lines"], [[2, 2]])
            self.assertEqual(files["b.py"]["uses"], ["a.py"])
            self.assertEqual(files["a.py"]["used_by"], ["b.py"])

    def test_deleted_file_has_no_lines(self):
        with Repo() as r:
            r.commit({"gone.py": "x = 1\n", "keep.py": "y = 2\n"})
            os.remove(os.path.join(r.path, "gone.py"))
            files = r.by_path(bodha.facts(r.path))
            self.assertEqual(files["gone.py"]["status"], "deleted")
            self.assertEqual(files["gone.py"]["lines"], [])


if __name__ == "__main__":
    unittest.main()
