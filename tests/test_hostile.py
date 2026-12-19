"""Hostile input, in the four words of the brief: empty, malformed, huge and ambiguous.
Plus misuse of the API and the command line. Two promises are tested:

1. the answer is git's answer (verdicts below were checked against git 2.55 with
   tools/check_hostile_expectations.py), and
2. nothing crashes: bad input gives a clear exclusa.Error (or TypeError for a wrong type), never a
   traceback, and nothing takes more than a few seconds.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import unittest

import exclusa
from exclusa import Error, Exclusa, parse
from tests.helpers import TreeCase

# (gitignore bytes, {path: expected ignored}) ; "x/" means a folder. Checked against git.
EMPTY = [
    (b"", {"a": False}),
    (b"\n\n\n", {"a": False}),
    (b"# only\n# comments\n", {"a": False, "# only": False}),
    (b"   \n \n", {"a": False}),
    (b"!\n", {"a": False}),
    (b"/\n", {"a": False, "d/": False}),
    (b"\\\n", {"a": False}),
    (b"*\n", {"a": True, "d/": True}),
    (b"**\n", {"a": True, "d/x": True}),
    (b"**/\n", {"a": False, "d/": True}),
    (b"/**\n", {"a": True}),
    (b"#\n", {"a": False}),
    (b"!*\n", {"a": False}),
]

MALFORMED = [
    (b"a[\n", {"a[": False, "a": False}),
    (b"[\n", {"[": False}),
    (b"[!\n", {"a": False}),
    (b"[]\n", {"a": False}),
    (b"[]a]\n", {"a": True, "]": True}),
    (b"[[:\n", {"a": False}),
    (b"[[:alpha\n", {"a": False}),
    (b"x\\\n", {"x": False}),
    (b"\xff\xfe\n", {"a": False}),
    (b"\xc3\n", {"\u00e9": False}),
    (b"a\x00b\n", {"a": True, "a b": False}),
    (b"\xef\xbb\xbf\xef\xbb\xbfa\n", {"a": False}),
    (b"a\r\r\nb\n", {"a": False, "b": True}),
    (b"a\n\rb\n", {"a": True, "b": False}),
    (b"*.log\n\x00\n!x.log\n", {"a.log": True, "x.log": False}),
    (b"[a-]\n", {"a": True, "-": True, "b": False}),
    (b"[-a]\n", {"a": True, "-": True}),
    (b"[a-\\]\n", {"a": False}),
]


class Empty(TreeCase):
    def test_degenerate_files(self):
        for gi, cases in EMPTY:
            with self.subTest(gitignore=gi):
                self.check(gi, cases)


class Malformed(TreeCase):
    def test_malformed_patterns_match_like_git_and_never_crash(self):
        for gi, cases in MALFORMED:
            with self.subTest(gitignore=gi):
                self.check(gi, cases)

    def test_invalid_utf8_path(self):
        if sys.platform == "win32":
            self.skipTest("Windows file names cannot hold invalid UTF-8")
        ex = self.ex(b"*\\xff*\n")
        self.assertIsInstance(ex.is_ignored(b"a\xffb", is_dir=False), bool)

    def test_nul_in_path_is_a_clear_error(self):
        ex = self.ex(b"*\n")
        with self.assertRaises(Error):
            ex.is_ignored("a\0b")

    def test_gitignore_that_is_a_folder_is_skipped_with_a_warning(self):
        self.mkdir(".gitignore")
        self.write("a")
        ex = self.ex()
        self.assertFalse(ex.is_ignored("a"))
        self.assertTrue(any("not a regular file" in w for w in ex.warnings))


class Fuzz(TreeCase):
    def test_random_bytes_never_crash(self):
        """Random byte patterns and random byte paths: every call returns an answer or raises
        exclusa.Error. explain() and lint() must cope too. (This test found a crash on paths with
        invalid UTF-8 on Windows.)"""
        import random

        from exclusa._lint import lint_bytes
        from exclusa.cli import _explain

        rng = random.Random(int(os.environ.get("EXCLUSA_FUZZ_SEED", "7")))
        alphabet = b"ab/*?[]!^-\\:#. \t\r\n\x00\xc3\xa9\xff"
        for _ in range(int(os.environ.get("EXCLUSA_FUZZ", "3000"))):
            gi = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
            self.write(".gitignore", gi)
            ex = Exclusa(self.root, ignorecase=rng.random() < 0.5)
            lint_bytes(gi, ignorecase=rng.random() < 0.5)
            for _ in range(5):
                path = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 30)))
                try:
                    d = ex.decide(path, is_dir=rng.random() < 0.3)
                except Error:
                    continue
                self.assertIsInstance(d.ignored, bool)
                for line in _explain(d):
                    self.assertIsInstance(line, str)


class Huge(TreeCase):
    def test_hundred_thousand_line_file(self):
        lines = b"".join(b"pattern-%d-*.tmp\n" % i for i in range(100_000)) + b"target\n"
        self.write("d/target")
        ex = self.ex(lines)
        t = time.perf_counter()
        self.assertTrue(ex.is_ignored("d/target"))
        self.assertFalse(ex.is_ignored("d"))
        self.assertLess(time.perf_counter() - t, 10)

    def test_ten_thousand_deep_path(self):
        ex = self.ex(b"*.c\n!keep.c\n")
        deep = "/".join(["d"] * 10_000)
        t = time.perf_counter()
        self.assertTrue(ex.is_ignored(deep + "/x.c", is_dir=False))
        self.assertFalse(ex.is_ignored(deep + "/keep.c", is_dir=False))
        self.assertLess(time.perf_counter() - t, 10)

    def test_megabyte_pattern_and_long_name(self):
        ex = self.ex(b"a" * 1_000_000 + b"*\n")
        name = "a" * 100_000
        self.assertFalse(ex.is_ignored(name, is_dir=False))

    def test_size_limit_is_exactly_100_mib(self):
        # git: a pattern file of 104,857,600 bytes or more is skipped with a warning.
        path = os.path.join(self.root, b".gitignore")
        with open(path, "wb") as f:
            f.write(b"*\n")
            f.truncate(100 * 1024 * 1024)
        self.write("a")
        ex = self.ex()
        self.assertFalse(ex.is_ignored("a"))
        self.assertTrue(any("100 MiB" in w for w in ex.warnings))
        with open(path, "r+b") as f:
            f.truncate(100 * 1024 * 1024 - 1)
        self.assertTrue(Exclusa(self.root, ignorecase=False).is_ignored("a"))

    def test_hostile_wildcards_finish_quickly(self):
        cases = [b"*" * 5000 + b"x", b"?" * 3000, b"**/" * 2000 + b"z", b"[a-z]" * 2000, b"a/**/" * 500 + b"b",
                 b"*a*a*a*a*a*a*a*a*a*a*a*a*a*a*a*a*a*a*a*b"]
        ex_paths = ["a" * 300, "/".join(["a"] * 300) + "/c", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]
        for pat in cases:
            ex = self.ex(pat + b"\n")
            for p in ex_paths:
                with self.subTest(pattern=pat[:30], path=p[:20]):
                    t = time.perf_counter()
                    ex.is_ignored(p, is_dir=False)
                    self.assertLess(time.perf_counter() - t, 5)

    def test_walk_twenty_thousand_files(self):
        for i in range(200):
            d = os.path.join(self.root, b"d%d" % i)
            os.mkdir(d)
            for j in range(100):
                open(os.path.join(d, b"f%d.%s" % (j, b"log" if j % 2 else b"py")), "wb").close()
        ex = self.ex(b"*.log\n")
        t = time.perf_counter()
        files = list(ex.walk())
        self.assertEqual(len(files), 200 * 50 + 1)  # the .gitignore itself is listed too
        self.assertLess(time.perf_counter() - t, 30)


class Ambiguous(TreeCase):
    def test_same_name_file_and_folder_pattern(self):
        self.check(b"foo/\n", {"foo": False, "x/foo/": True})

    def test_path_spellings_mean_the_same_path(self):
        self.write("a/b.log")
        ex = self.ex(b"*.log\n")
        for p in ("a/b.log", "./a/b.log", "a//b.log", "a/./b.log", "a/x/../b.log"):
            with self.subTest(p=p):
                self.assertTrue(ex.is_ignored(p))
        anchored = self.ex(b"/a/b.log\n")
        self.assertTrue(anchored.is_ignored("a/x/../b.log"))  # ".." really goes back up
        self.assertFalse(anchored.is_ignored("a/x/b.log", is_dir=False))

    def test_absolute_path_inside_and_outside(self):
        self.write("a.log")
        ex = self.ex(b"*.log\n")
        self.assertTrue(ex.is_ignored(os.path.join(self.root, b"a.log")))
        with self.assertRaises(Error):
            ex.is_ignored("../outside.log")
        with self.assertRaises(Error):
            ex.is_ignored(".")

    def test_trailing_slash_means_folder(self):
        ex = self.ex(b"build/\n")
        self.assertTrue(ex.is_ignored("build/"))
        self.assertFalse(ex.is_ignored("build", is_dir=False))

    @unittest.skipUnless(sys.platform == "win32", "backslash is a separator only on Windows")
    def test_backslash_separator_on_windows(self):
        self.write("a/b.log")
        self.assertTrue(self.ex(b"a/*.log\n").is_ignored("a\\b.log"))

    def test_ignorecase_folds_ascii_only_raw_bytes(self):
        # Latin-1 \xc9 is "E with acute" in upper case, \xe9 in lower case. git folds ASCII only.
        ex = self.ex(b"\xc9t\n", ignorecase=True)
        self.assertFalse(ex.is_ignored(b"\xe9t", is_dir=False))
        self.assertTrue(ex.is_ignored(b"\xc9T", is_dir=False))

    def test_walk_keeps_files_a_negation_brings_back(self):
        self.write("a.log")
        self.write("keep.log")
        self.write("b.txt")
        ex = self.ex(b"*.log\n!keep.log\n")
        self.assertEqual(sorted(ex.walk()), [".gitignore", "b.txt", "keep.log"])

    def test_ignorecase_folds_ascii_only(self):
        self.check("ABC\n\u00c9t\u00e9\n".encode(), {"abc": True}, ignorecase=True)
        ex = Exclusa(self.root, ignorecase=True)
        self.assertFalse(ex.is_ignored("\u00e9t\u00e9", is_dir=False))  # É is not folded to é, as in git


class Misuse(TreeCase):
    def test_wrong_types(self):
        ex = self.ex(b"*\n")
        for bad in (None, 42, ["a"], 3.5):
            with self.subTest(bad=bad), self.assertRaises(TypeError):
                ex.is_ignored(bad)
        with self.assertRaises(TypeError):
            parse("text, not bytes")

    def test_bad_roots(self):
        with self.assertRaises(Error):
            Exclusa(os.path.join(self.root, b"missing"))
        self.write("file")
        with self.assertRaises(Error):
            Exclusa(os.path.join(self.root, b"file"))

    def test_pathlib_bytes_str_agree(self):
        import pathlib

        self.write("a.log")
        ex = self.ex(b"*.log\n")
        answers = {ex.is_ignored("a.log"), ex.is_ignored(b"a.log"), ex.is_ignored(pathlib.PurePosixPath("a.log"))}
        self.assertEqual(answers, {True})

    def test_one_shot_helper(self):
        self.write("a.log")
        self.write(".gitignore", b"*.log\n")
        self.assertTrue(exclusa.is_ignored("a.log", root=self.root, ignorecase=False))


def cli(*args, cwd, stdin=None, env=None):
    e = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if env:
        e.update(env)
    return subprocess.run([sys.executable, "-m", "exclusa", *args], cwd=cwd, input=stdin, capture_output=True, env=e, timeout=120)


class CommandLine(TreeCase):
    def test_no_command(self):
        self.assertEqual(cli(cwd=self.root).returncode, 2)

    def test_check_without_paths_is_an_error(self):
        r = cli("check", cwd=self.root)
        self.assertEqual(r.returncode, 128)
        self.assertIn(b"no paths", r.stderr)
        self.assertNotIn(b"Traceback", r.stderr)

    def test_missing_root(self):
        r = cli("--root", "does-not-exist", "check", "a", cwd=self.root)
        self.assertEqual(r.returncode, 128)
        self.assertNotIn(b"Traceback", r.stderr)

    def test_path_outside_root(self):
        r = cli("explain", "../../x", cwd=self.root)
        self.assertEqual(r.returncode, 128)
        self.assertNotIn(b"Traceback", r.stderr)

    def test_lint_missing_file(self):
        r = cli("lint", "nope.gitignore", cwd=self.root)
        self.assertEqual(r.returncode, 128)
        self.assertNotIn(b"Traceback", r.stderr)

    def test_check_exit_codes_and_stdin(self):
        self.write(".gitignore", b"*.log\n")
        self.write("a.log")
        self.write("b.txt")
        self.assertEqual(cli("check", "a.log", cwd=self.root).returncode, 0)
        self.assertEqual(cli("check", "b.txt", cwd=self.root).returncode, 1)
        r = cli("check", "--stdin", cwd=self.root, stdin=b"a.log\nb.txt\n\n")
        self.assertEqual(r.returncode, 0)
        self.assertIn(b"a.log", r.stdout)
        self.assertNotIn(b"b.txt", r.stdout)

    def test_non_ascii_output_on_a_legacy_console(self):
        self.write(".gitignore", "*.t\u00e9\n".encode())
        self.write("caf\u00e9.t\u00e9")
        r = cli("explain", "caf\u00e9.t\u00e9", cwd=self.root, env={"PYTHONIOENCODING": "cp1252:strict"})
        self.assertEqual(r.returncode, 0)
        self.assertNotIn(b"Traceback", r.stderr)
        r = cli("explain", "caf\u00e9.t\u00e9", cwd=self.root, env={"PYTHONIOENCODING": "ascii:strict"})
        self.assertEqual(r.returncode, 0)
        self.assertNotIn(b"Traceback", r.stderr)

    def test_ls_lists_only_kept_files(self):
        self.write(".gitignore", b"build/\n*.log\n")
        self.write("build/x")
        self.write("a.log")
        self.write("src/main.py")
        r = cli("ls", cwd=self.root)
        self.assertEqual(r.stdout.decode().split(), [".gitignore", "src/main.py"])


if __name__ == "__main__":
    unittest.main()
