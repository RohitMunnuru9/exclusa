"""Public API contracts, POSIX classes and incomplete comparisons."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from exclusa import cli, prove, wildmatch


class Contracts(unittest.TestCase):
    def test_literal_prefix_scanner(self):
        from exclusa._patterns import simple_length
        from exclusa._wildmatch import is_glob_special

        for value in range(256):
            pattern = b"literal" + bytes([value]) + b"x"
            self.assertEqual(simple_length(pattern), 7 if is_glob_special(value) else 9)

    def test_character_classes(self):
        fixtures = {
            "alnum": ("z0", "_"), "alpha": ("aZ", "0"), "blank": (" \t", "\n"),
            "cntrl": ("\t\x7f", "A"), "digit": ("09", "x"), "graph": ("!8", " "),
            "lower": ("az", "A"), "print": (" ~", "\x7f"), "punct": ("-!", "0"),
            "space": (" \t\r\n", "\v\f"), "upper": ("AZ", "a"), "xdigit": ("0afF", "g"),
        }
        for name, (inside, outside) in fixtures.items():
            for char in inside + outside:
                with self.subTest(name=name, char=char):
                    pattern = f"[[:{name}:]]".encode()
                    self.assertEqual(wildmatch(pattern, char.encode(), pathname=False), char in inside)

    def test_cli_commands(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, ".gitignore")
            path.write_bytes(b"out/\n!out/keep\n")
            Path(root, "x").touch()
            for command, status, expected in [
                (["explain", "out/keep"], 0, "no effect"),
                (["check", "-n", "x", "out/a"], 0, "out/a"),
                (["check", "-n", "x"], 1, "::"),
                (["ls"], 0, "x"),
                (["lint", str(path)], 1, "dead-negation"),
            ]:
                with self.subTest(command=command), redirect_stdout(StringIO()) as output:
                    self.assertEqual(cli.main(["--root", root] + command), status)
                    self.assertIn(expected, output.getvalue())

    def test_cli_stream(self):
        with tempfile.TemporaryDirectory() as root, patch("sys.stdin", StringIO("\nabc\n")):
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(cli.main(["--root", root, "check", "-n", "--stdin"]), 1)
                self.assertIn("abc", output.getvalue())

    def test_empty_lint_and_missing_file(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "ignore")
            with redirect_stderr(StringIO()):
                self.assertEqual(cli.main(["lint", str(path)]), 128)
            path.touch()
            with redirect_stdout(StringIO()):
                self.assertEqual(cli.main(["lint", str(path)]), 0)

    def test_oracle_deadline_and_failure(self):
        for method in (prove.git_ignored, prove.git_ls_kept):
            args = (".", [b"x"], False) if method is prove.git_ignored else (".", False)
            with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("git", 1)):
                self.assertIsNone(method(*args))
            with patch("subprocess.run", return_value=subprocess.CompletedProcess("git", 128)):
                self.assertIsNone(method(*args))

    def test_no_git(self):
        with patch("shutil.which", return_value=None), redirect_stdout(StringIO()):
            self.assertEqual(prove.main([]), 2)
            self.assertEqual(prove.main(["--matrix"]), 2)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_disagreement_is_visible(self):
        with patch.object(prove, "git_ls_kept", return_value={b"impossible-file"}):
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(prove.main(["--cases", "1", "--seed", "42"]), 1)
                self.assertIn("WALK MISMATCH", output.getvalue())

    def test_reject_record_outside_matrix(self):
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
            prove.main(["--record", "out.json"])
