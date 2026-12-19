"""exclusa against git's own answers, recorded and live.

Recorded: tests/data/differential_*.json hold git's verdicts for 1,200 random .gitignore files
(written by the generator in exclusa/prove.py, not by hand) on a fixed tree of 556 files and
folders: 667,200 decisions, case-sensitive and case-insensitive. This needs no git.

Live: if git is installed, a short run of `python -m exclusa.prove` builds fresh random trees and
asks the git on this machine directly.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from exclusa import Exclusa

DATA = os.path.join(os.path.dirname(__file__), "data")


class Recorded(unittest.TestCase):
    def check_file(self, name: str) -> None:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            rec = json.load(f)
        paths = [(p.encode("utf-8"), d) for p, d in rec["paths"]]
        tmp = tempfile.mkdtemp(prefix="exclusa-diff-")
        bad = []
        checked = 0
        try:
            for content, verdicts in rec["cases"]:
                with open(os.path.join(tmp, ".gitignore"), "wb") as f:
                    f.write(content.encode("latin-1"))
                ex = Exclusa(tmp, ignorecase=rec["ignorecase"], info_exclude=False)
                for (p, is_dir), v in zip(paths, verdicts):
                    checked += 1
                    if ex.is_ignored(p, is_dir=is_dir) != (v == "1"):
                        bad.append(f".gitignore={content.encode('latin-1')!r} path={p!r} git={'ignored' if v == '1' else 'kept'}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertGreater(checked, 200_000)
        self.assertEqual(bad, [], f"{len(bad)} of {checked} decisions differ from {rec['git']}:\n" + "\n".join(bad[:20]))

    def test_case_sensitive(self):
        self.check_file("differential_cs.json")

    def test_case_insensitive(self):
        self.check_file("differential_ci.json")


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class Live(unittest.TestCase):
    def test_against_this_machines_git(self):
        from exclusa.prove import run_matrix

        self.assertEqual(run_matrix(cases=25, seed=int.from_bytes(os.urandom(2), "big"), ignorecase=False), 0)


if __name__ == "__main__":
    unittest.main()
