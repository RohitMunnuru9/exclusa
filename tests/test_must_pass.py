"""The cases most implementations get wrong. Every expected answer here was checked against
git 2.55 (Windows) and 2.53 (Linux) with `git check-ignore`; the live differential test re-checks
the general behaviour against whatever git is installed."""

from __future__ import annotations

from tests.helpers import TreeCase


class ParentDirectoryRule(TreeCase):
    def test_reinclude_inside_excluded_folder_is_impossible(self):
        # The famous one: "!" cannot bring back a file whose folder is excluded.
        self.check(b"config/\n!config/.env.example\n", {"config/.env.example": True, "config/app.yml": True})

    def test_bare_name_excludes_folder_and_contents(self):
        self.check(b"build\n!keep.log\n", {"build/keep.log": True, "keep.log": False})

    def test_double_star_contents_can_be_reincluded(self):
        self.check(b"d/**\n!d/keep.txt\n", {"d/keep.txt": False, "d/other.txt": True})

    def test_folder_rule_cannot_be_reincluded(self):
        self.check(b"d/\n!d/keep.txt\n", {"d/keep.txt": True})

    def test_star_matches_subfolder_which_hides_contents(self):
        # The docs suggest foo/* does not match foo/bar/hello.c; git ignores it because foo/bar matches.
        self.check(b"foo/*\n", {"foo/bar/hello.c": True, "foo/x": True})

    def test_folder_named_like_a_file_pattern(self):
        self.check(b"*.yaml\n", {"dir.yaml/x": True, "a.yaml": True, "a.yml": False})

    def test_allow_list_idiom(self):
        self.check(b"*\n!*/\n!*.py\n", {"sub/": False, "sub/a.py": False, "sub/a.txt": True, "top.py": False})


class Anchoring(TreeCase):
    def test_leading_slash_anchors(self):
        self.check(b"/foo\n", {"foo": True, "a/foo": False})

    def test_middle_slash_anchors(self):
        self.check(b"a/b\n", {"a/b": True, "x/a/b": False})

    def test_trailing_slash_floats(self):
        self.check(b"foo/\n", {"foo/": True, "x/foo/": True, "y/foo": False})

    def test_doublestar_prefix_matches_top_level(self):
        self.check(b"**/foo\n", {"foo": True, "a/b/foo": True})

    def test_escaped_slash_after_doublestar_does_not_match_top_level(self):
        self.check(b"**\\/foo\n", {"foo": False})

    def test_doublestar_after_a_letter_is_an_ordinary_star(self):
        # git 2.52+: "**" is special only after "/". Found by the differential prover against git.
        self.check(b"foo**/bar\n", {"foobar": False, "foox/bar": True, "foo/x/bar": False})
        self.check(b"/!b**/**/\n", {"!bang/": False})

    def test_star_runs(self):
        self.check(b"**.log\n", {"a.log": True, "d/b.log": True})


class Brackets(TreeCase):
    def test_backwards_range_matches_its_first_character(self):
        self.check(b"[z-a]\n", {"z": True, "a": False, "m": False})

    def test_slash_in_bracket_anchors(self):
        self.check(b"[a/b]\n", {"a": True, "x/a": False})

    def test_posix_classes(self):
        self.check(b"f[[:digit:]]\n", {"f1": True, "fx": False})

    def test_unknown_class_kills_the_line(self):
        self.check(b"f[[:foo:]]\n", {"f1": False, "fo": False})

    def test_unknown_class_kills_the_line_even_with_other_members(self):
        # git aborts the whole match; it does not just skip the unknown class.
        self.check(b"f[[:foo:]1]\n", {"f1": False})

    def test_range_includes_both_ends(self):
        self.check(b"[a-c]\n", {"a": True, "c": True, "d": False})

    def test_unterminated_class_is_a_plain_set(self):
        self.check(b"f[[:digit]\n", {"fd": True, "f1": False})

    def test_both_negations(self):
        self.check(b"[!a]x\n[^b]y\n", {"ax": False, "bx": True, "by": False, "ay": True})

    def test_close_bracket_first(self):
        self.check(b"[]]\n", {"]": True})

    def test_unclosed_bracket_matches_nothing(self):
        self.check(b"a[b\n", {"a[b": False, "ab": False})

    def test_upper_case_in_bracket_never_matches_with_ignorecase(self):
        # A real git quirk, reproduced on purpose: the text is folded, the bracket is not.
        self.check(b"[CD]1\n", {"C1": False, "c1": False}, ignorecase=True)


class LineReading(TreeCase):
    def test_escapes(self):
        self.check(b"\\#notes\n\\!important\n", {"#notes": True, "!important": True})

    def test_trailing_spaces(self):
        self.check(b"foo   \nbar\\ \n", {"foo": True, "bar ": True, "bar": False})

    def test_trailing_tab_is_kept(self):
        self.check(b"foo\t\n", {"foo": False})
        # Exercise the trimming loop as well as the no-space fast path.
        ex = self.ex(b"foo\t  \n")
        self.assertFalse(ex.is_ignored("foo", is_dir=False))
        self.assertTrue(ex.is_ignored("foo\t", is_dir=False))

    def test_indented_hash_is_a_pattern(self):
        self.check(b" #x\n", {" #x": True})

    def test_bom_only_at_start(self):
        self.check(b"\xef\xbb\xbfa\n\xef\xbb\xbfb\n", {"a": True, "b": False})

    def test_crlf(self):
        self.check(b"a\r\nb\r\n", {"a": True, "b": True})

    def test_cr_only_file_is_one_line(self):
        self.check(b"a\rb\r", {"a": False, "b": False})

    def test_nul_cuts_the_line(self):
        self.check(b"ab\0cd\n", {"ab": True})

    def test_utf16_file_ignores_nothing(self):
        self.check("node_modules\n".encode("utf-16"), {"node_modules/": False})

    def test_bytes_not_characters(self):
        self.check("caf?\ncaf??x\n".encode(), {"café": False, "caféx": True})


class Precedence(TreeCase):
    def test_nested_file_overrides_parent(self):
        self.write("sub/.gitignore", b"!*.log\n")
        self.check(b"*.log\n", {"sub/a.log": False, "a.log": True})

    def test_gitignore_inside_excluded_folder_is_never_read(self):
        self.write("out/.gitignore", b"!keep\n")
        self.check(b"out/\n", {"out/keep": True})

    def test_info_exclude_and_excludes_file(self):
        self.write(".git/info/exclude", b"*.tmp\n!x.bak\n")
        self.write("global-ignore", b"*.bak\n")
        self.write(".gitignore", b"!a.tmp\n")
        self.write("a.tmp")
        self.write("b.tmp")
        self.write("x.bak")
        self.write("y.bak")
        ex = self.ex(excludes_file=self.root + b"/global-ignore")
        self.assertFalse(ex.is_ignored("a.tmp"))  # .gitignore beats info/exclude
        self.assertTrue(ex.is_ignored("b.tmp"))
        self.assertFalse(ex.is_ignored("x.bak"))  # info/exclude beats core.excludesFile
        self.assertTrue(ex.is_ignored("y.bak"))


class NeverHangs(TreeCase):
    def test_doublestar_chain_that_hangs_git(self):
        import time

        pat = b"a" + b"/**/b" * 50 + b"/c\n"
        path = "a/" + "b/" * 60 + "x"
        self.write(path)
        ex = self.ex(pat)
        t = time.perf_counter()
        self.assertFalse(ex.is_ignored(path))
        self.assertLess(time.perf_counter() - t, 5.0)

    def test_star_a_twenty_thousand_times(self):
        import time

        self.write("aaaa")
        ex = self.ex(b"*a" * 20000 + b"\n")
        t = time.perf_counter()
        self.assertFalse(ex.is_ignored("aaaa"))
        self.assertLess(time.perf_counter() - t, 10.0)
