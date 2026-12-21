"""Mutation testing: break one rule of git's behaviour at a time and check the tests notice.

    python tools/mutate.py            run every mutant (a few minutes)
    python tools/mutate.py --list     only list them

A test suite that passes proves little if it would also pass with the code broken. Each mutant
below is a small, deliberate edit to the real source that removes or bends exactly one rule
(trailing-space trimming, the parent-folder rule, "**" handling, ...). For each one this script
copies the repository to a temporary folder, applies the edit, and runs the tests. A mutant is
"killed" when at least one test fails. Every mutant must be killed.

The working tree is never modified.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (file, original text, mutated text, the rule it breaks)
MUTANTS = [
    ("exclusa/_patterns.py", "    if data.startswith(_BOM):", "    if False:", "a UTF-8 BOM at the start is skipped"),
    ("exclusa/_patterns.py", "        if raw.endswith(b\"\\r\"):", "        if False:", "one CR before LF is dropped"),
    ("exclusa/_patterns.py", "        if not raw or raw[0] == 35:  # empty, or a comment", "        if not raw:",
     "lines starting with # are comments"),
    ("exclusa/_patterns.py", "        if not raw or raw[0] == 35:  # empty, or a comment",
     "        if not raw or raw.lstrip()[:1] == b\"#\":", "only a # in the first byte makes a comment"),
    ("exclusa/_patterns.py", "        nul = raw.find(b\"\\0\")", "        nul = -1", "a NUL byte ends the line"),
    ("exclusa/_patterns.py", "        if c == 32:", "        if c in (32, 9):", "only spaces are trimmed, never tabs"),
    ("exclusa/_patterns.py", "        elif c == 92:  # backslash: the next byte is escaped", "        elif False:",
     "an escaped trailing space is kept"),
    ("exclusa/_patterns.py", "    negative = text.startswith(b\"!\")", "    negative = False", "! negates a rule"),
    ("exclusa/_patterns.py", "    dir_only = text.endswith(b\"/\")", "    dir_only = False", "a trailing / means folders only"),
    ("exclusa/_patterns.py", "        no_dir=b\"/\" not in text,", "        no_dir=True,",
     "a pattern with a / is anchored to its folder"),
    ("exclusa/_patterns.py", "    if st.st_size >= MAX_FILE_SIZE:", "    if st.st_size > MAX_FILE_SIZE:",
     "files of exactly 100 MiB are skipped"),
    ("exclusa/_patterns.py", "    return a.lower() == b.lower()  # bytes.lower() folds ASCII only, like git",
     "    return a.decode('latin-1').casefold() == b.decode('latin-1').casefold()", "case folding is ASCII only"),
    ("exclusa/_patterns.py", "    if pat.dir_only and not is_dir:", "    if False:", "folder-only rules skip files"),
    ("exclusa/_patterns.py", "                for j in range(first + (1 if last else 0), n + 1):",
     "                for j in range(first, n + 1):", "a trailing ** needs at least one more folder (one-pass matcher)"),
    ("exclusa/_wildmatch.py", "                if pathname and t_ch == _SLASH:", "                if False:",
     "? does not match /"),
    ("exclusa/_wildmatch.py", "                    match_slash = not pathname", "                    match_slash = True",
     "a single * does not cross /"),
    ("exclusa/_wildmatch.py", "(prev_p < 0 and self.boundary)", "(prev_p < 0)",
     "** after a literal prefix is an ordinary * (git 2.52+)"),
    ("exclusa/_wildmatch.py", "                        if nxt == _SLASH and self.dowild(p + 1, t) == MATCH:",
     "                        if False:", "**/ can match zero folders"),
    ("exclusa/_wildmatch.py", "                if p_ch == _CARET:", "                if False:", "[^...] negates like [!...]"),
    # (A mutant that makes ranges exclude their FIRST character is equivalent: git's matcher already
    # tests that character on its own before it reads the "-", so no answer can change. Not listed.)
    ("exclusa/_wildmatch.py", "                        if prev_ch <= t_ch <= p_ch:",
     "                        if prev_ch <= t_ch < p_ch:",
     "ranges include their last character"),
    ("exclusa/_wildmatch.py",
     "                    elif t_ch == p_ch:\n                        matched_class = True\n                    prev_ch = p_ch",
     "                    elif t_ch == p_ch and P[p + 1 : p + 2] != b\"-\":\n                        matched_class = True\n"
     "                    prev_ch = p_ch", "[z-a] still matches z (the first character is tested on its own)"),
    ("exclusa/_wildmatch.py", "                                return ABORT_ALL  # malformed [:class:]",
     "                                hit = False", "an unknown [:class:] makes the line match nothing"),
    ("exclusa/_wildmatch.py", "                if matched_class == negated or (pathname and t_ch == _SLASH):",
     "                if matched_class == negated:", "a bracket never matches /"),
    ("exclusa/_wildmatch.py", "            if fold:\n                t_ch = _lower(t_ch)\n                p_ch = _lower(p_ch)",
     "            if fold:\n                t_ch = _lower(t_ch)\n                p_ch = _lower(p_ch)\n"
     "                P = P.lower()", "upper-case letters in [...] never match with ignorecase (git's quirk)"),
    ("exclusa/_wildmatch.py", "        need += 1\n        if c == _SLASH:", "        need += 2\n        if c == _SLASH:",
     "the length pre-check never rejects a possible match"),
    ("exclusa/_engine.py", "            if pat is not None and not pat.negative:\n                if is_dir is None:",
     "            if False:\n                if is_dir is None:", "an excluded folder hides everything inside it"),
    ("exclusa/_engine.py", "                lists.insert(0, sub)", "                lists.append(sub)",
     "the deepest .gitignore wins over its parents"),
    ("exclusa/_engine.py", "            for pat in reversed(pats):", "            for pat in pats:",
     "the last matching line wins"),
    ("exclusa/_engine.py", "        pat = self._last_match(lists + self._global, rel, is_dir, rel)",
     "        pat = self._last_match(self._global + lists, rel, is_dir, rel)", ".gitignore files beat info/exclude"),
    ("exclusa/_engine.py", "                parts.pop()", "                pass", "a/x/../b is the same path as a/b"),
    ("exclusa/_engine.py", "                if pat is not None and not pat.negative:\n                    continue",
     "                if pat is not None:\n                    continue", "ls keeps files matched by a ! rule"),
    ("exclusa/_lint.py", "            dead = _dead_negation(pats, pat, ignorecase)", "            dead = None",
     "lint reports dead ! rules"),
]

# Fast tests first; -f stops at the first failure, so killed mutants finish quickly.
TESTS = ["tests.test_must_pass", "tests.test_lint", "tests.test_hostile.Empty", "tests.test_hostile.Malformed",
         "tests.test_hostile.Ambiguous", "tests.test_hostile.Huge.test_size_limit_is_exactly_100_mib",
         "tests.test_hostile.CommandLine.test_ls_lists_only_kept_files", "tests.test_selfcheck",
         "tests.test_templates", "tests.test_differential.Recorded"]


def main() -> int:
    if "--list" in sys.argv:
        for i, (f, _, _, rule) in enumerate(MUTANTS, 1):
            print(f"{i:2}. {f}: {rule}")
        return 0
    killed = 0
    survivors = []
    t0 = time.time()
    for i, (path, old, new, rule) in enumerate(MUTANTS, 1):
        tmp = tempfile.mkdtemp(prefix="exclusa-mutant-")
        try:
            ignore = shutil.ignore_patterns(".git", "__pycache__", "dist", ".venv", "htmlcov")
            shutil.copytree(HERE, os.path.join(tmp, "repo"), ignore=ignore)
            repo = os.path.join(tmp, "repo")
            target = os.path.join(repo, path)
            with open(target, encoding="utf-8") as f:
                src = f.read()
            if src.count(old) != 1:
                print(f"{i:2}. CANNOT APPLY ({src.count(old)} matches): {rule}")
                survivors.append(rule + " (could not be applied)")
                continue
            with open(target, "w", encoding="utf-8") as f:
                f.write(src.replace(old, new))
            r = subprocess.run([sys.executable, "-m", "unittest", "-f", *TESTS], cwd=repo, capture_output=True, text=True,
                               timeout=1800)
            if r.returncode != 0:
                killed += 1
                failed = next((line for line in r.stderr.splitlines() if line.startswith(("FAIL:", "ERROR:"))), "a test failed")
                print(f"{i:2}. killed   {rule}  <- {failed[:90]}")
            else:
                survivors.append(rule)
                print(f"{i:2}. SURVIVED {rule}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{killed} of {len(MUTANTS)} mutants killed, {len(survivors)} survived, {time.time() - t0:.0f}s")
    return 0 if not survivors else 1


if __name__ == "__main__":
    sys.exit(main())
