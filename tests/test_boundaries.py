"""Safety of user paths and failure semantics of the live comparison."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from exclusa import Error, Exclusa, cli, prove


class Boundaries(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_metadata(self):
        (self.root / ".git").mkdir()
        (self.root / ".git/config").touch()
        ex = Exclusa(self.root)
        self.assertEqual(list(ex.walk()), [])
        with self.assertRaises(Error):
            list(ex.walk(".git"))

    def test_linked_parent(self):
        repo = self.root / "repo"
        repo.mkdir()
        try:
            (repo / "link").symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        ex = Exclusa(repo)
        with self.assertRaises(Error):
            list(ex.walk("link"))
        with self.assertRaises(Error):
            ex.decide("link/file")

    def test_deep_ignored_path(self):
        (self.root / ".gitignore").write_bytes(b"out/\n")
        d = Exclusa(self.root).decide("out/" + "d/" * 10000 + "f", is_dir=False)
        self.assertEqual(d.via_parent, "out")

    def test_try_rejects_outside_and_metadata(self):
        for path in ("../outside", ".git/config", "", "a/../../x"):
            with self.subTest(path=path), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["try", "*", path]), 128)

    def test_try_does_not_replace_the_rules(self):
        with patch("shutil.which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["try", ".gitignore", ".gitignore"]), 0)

    def test_prover_rejects_empty_runs(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            prove.main(["--cases", "0"])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_failed_oracle_is_inconclusive(self):
        with patch.object(prove, "git_ls_kept", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(prove.run(1, 42, False), 2)
        output = self.root / "answers.json"
        with patch.object(prove, "git_ignored", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(prove.run_matrix(1, 42, False, str(output)), 2)
            self.assertFalse(output.exists())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_directory_queries(self):
        for path, expected in (("cache/", 0), ("cache", 1), ("cache/data", 0)):
            with contextlib.redirect_stdout(io.StringIO()) as result:
                self.assertEqual(cli.main(["try", "cache/", path]), expected)
            self.assertIn("same answer", result.getvalue())

    def test_environment(self):
        with patch.dict(os.environ, GIT_DIR="other", GIT_WORK_TREE="other"):
            self.assertNotIn("GIT_DIR", prove._git_env("."))
            self.assertNotIn("GIT_WORK_TREE", prove._git_env("."))
