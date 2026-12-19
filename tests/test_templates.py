"""Every official GitHub .gitignore template (github/gitignore, CC0), checked against the answers
git gave for it. The answers were recorded by tools/record_templates.py from a real git; this test
needs no git, so it runs anywhere with the single test command.

These templates were written by GitHub's maintainers and thousands of contributors, not by us.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from exclusa import Exclusa

DATA = os.path.join(os.path.dirname(__file__), "data")


class OfficialTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(os.path.join(DATA, "templates_expected.json"), encoding="utf-8") as f:
            cls.record = json.load(f)

    def test_recording_is_complete(self):
        self.assertGreaterEqual(len(self.record["templates"]), 300)
        self.assertGreater(sum(len(v) for v in self.record["templates"].values()), 30000)

    def test_every_template_agrees_with_git(self):
        tmp = tempfile.mkdtemp(prefix="exclusa-tpl-")
        mismatches = []
        checked = 0
        try:
            for name, rows in sorted(self.record["templates"].items()):
                with open(os.path.join(DATA, "templates", name), "rb") as f:
                    data = f.read()
                with open(os.path.join(tmp, ".gitignore"), "wb") as f:
                    f.write(data)
                ex = Exclusa(tmp, ignorecase=self.record["ignorecase"], info_exclude=False)
                for path, is_dir, git_says in rows:
                    checked += 1
                    if ex.is_ignored(path, is_dir=is_dir) != git_says:
                        mismatches.append(f"{name}: {path} ({'dir' if is_dir else 'file'}) git says ignored={git_says}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(mismatches, [], f"{len(mismatches)} of {checked} paths differ from git:\n" + "\n".join(mismatches[:30]))


if __name__ == "__main__":
    unittest.main()
