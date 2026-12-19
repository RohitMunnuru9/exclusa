"""lint reports only behaviour that git really has (each case also appears in test_must_pass)."""

from __future__ import annotations

import os
import unittest

from exclusa._lint import lint_bytes

DATA = os.path.join(os.path.dirname(__file__), "data", "templates")


def codes(data: bytes, **kw) -> list[str]:
    return [code for _, code, _ in lint_bytes(data, **kw)]


class Lint(unittest.TestCase):
    def test_dead_negation(self):
        self.assertIn("dead-negation", codes(b"config/\n!config/.env.example\n"))

    def test_negation_that_works_is_not_reported(self):
        self.assertEqual(codes(b"config/*\n!config/.env.example\n"), [])

    def test_folder_revived_later_is_not_dead(self):
        self.assertEqual(codes(b"x/\n!x/a\n!x/\n"), [])

    def test_official_prestashop_template_has_18_dead_negations(self):
        with open(os.path.join(DATA, "Prestashop.gitignore"), "rb") as f:
            self.assertEqual(codes(f.read()).count("dead-negation"), 18)

    def test_never_matching_lines(self):
        for line in (b"a[b\n", b"f[[:foo:]]\n", b"a//b\n", b"./x\n", b"../x\n"):
            with self.subTest(line=line):
                self.assertIn("never-matches", codes(line))

    def test_utf16_file(self):
        self.assertIn("utf16", codes("node_modules\n".encode("utf-16")))

    def test_cr_only_file(self):
        self.assertIn("cr-only", codes(b"a\rb\r"))

    def test_trailing_space_and_tab(self):
        self.assertIn("trailing-space", codes(b"foo  \n"))
        self.assertIn("trailing-tab", codes(b"foo\t\n"))
        self.assertNotIn("trailing-space", codes(b"foo\\ \n"))

    def test_indented_comment(self):
        self.assertIn("indented-comment", codes(b"  # note\n"))

    def test_upper_case_bracket_with_ignorecase(self):
        self.assertIn("ignorecase-bracket", codes(b"[CD]1\n", ignorecase=True))
        self.assertNotIn("ignorecase-bracket", codes(b"[CD]1\n", ignorecase=False))
        self.assertNotIn("ignorecase-bracket", codes(b"[[:upper:]]\n", ignorecase=True))

    def test_clean_file(self):
        self.assertEqual(codes(b"# comment\n*.log\nbuild/*\n!build/keep/\n"), [])
