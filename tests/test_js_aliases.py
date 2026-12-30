"""Path aliases from tsconfig.json / jsconfig.json, common in Next.js and AI-built apps.

Found by the 88-repo evaluation: JavaScript and TypeScript recall was 72% before this.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402
from test_facts import Repo, write  # noqa: E402

TSCONFIG = """{
  // comments and trailing commas, as tsconfig allows
  "compilerOptions": {
    "baseUrl": ".",
    "paths": { "@/*": ["./src/*"], "~lib": ["./src/lib/index.ts"], },
    /* "paths": {} */
  },
  "include": ["https://not-a-comment.example"],
}
"""


class AliasTest(unittest.TestCase):
    def uses(self, files, path, edit):
        with Repo() as r:
            r.commit(files)
            write(r.path, path, files[path] + edit)
            return r.by_path(bodha.facts(r.path))[path]["uses"]

    def test_star_alias_and_exact_alias(self):
        files = {"tsconfig.json": TSCONFIG, "src/lib/index.ts": "export const a = 1;\n",
                 "src/lib/db.ts": "export const db = 1;\n",
                 "src/app/page.tsx": "import { db } from '@/lib/db';\nimport { a } from '~lib';\nimport React from 'react';\n"}
        self.assertEqual(self.uses(files, "src/app/page.tsx", "db;\n"), ["src/lib/db.ts", "src/lib/index.ts"])

    def test_base_url_without_paths(self):
        files = {"jsconfig.json": '{"compilerOptions": {"baseUrl": "src"}}',
                 "src/util/time.js": "export const now = 1;\n",
                 "src/main.js": "import { now } from 'util/time';\n"}
        self.assertEqual(self.uses(files, "src/main.js", "now;\n"), ["src/util/time.js"])

    def test_nearest_config_extends_a_shared_base(self):
        # paths come from the base config and resolve against the folder that defines them
        files = {"tsconfig.base.json": '{"compilerOptions": {"paths": {"@ui/*": ["packages/ui/src/*"]}}}',
                 "apps/web/tsconfig.json": '{"extends": "../../tsconfig.base.json"}',
                 "packages/ui/src/button.tsx": "export const Button = 1;\n",
                 "apps/web/page.tsx": "import { Button } from '@ui/button';\n"}
        self.assertEqual(self.uses(files, "apps/web/page.tsx", "Button;\n"), ["packages/ui/src/button.tsx"])

    def test_package_imports_stay_unlinked(self):
        files = {"tsconfig.json": TSCONFIG, "src/a.ts": "import x from 'lodash';\n"}
        self.assertEqual(self.uses(files, "src/a.ts", "x;\n"), [])


if __name__ == "__main__":
    unittest.main()
