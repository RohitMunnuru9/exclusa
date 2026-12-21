"""Replay committed answers and reconcile the totals of the historical Git runs.

    python verify.py            print the results table
    python verify.py --check    also fail if README.md shows different numbers

Historical timings and external comparisons are not rerun by this command.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from exclusa import Exclusa  # noqa: E402
from exclusa._lint import lint_bytes  # noqa: E402
from pathlib import Path

DATA = os.path.join(HERE, "tests", "data")


def templates() -> tuple[int, int, int, str]:
    with open(os.path.join(DATA, "templates_expected.json"), encoding="utf-8") as f:
        rec = json.load(f)
    tmp = tempfile.mkdtemp()
    checked = bad = 0
    try:
        for name, rows in rec["templates"].items():
            with open(os.path.join(DATA, "templates", name), "rb") as src, open(os.path.join(tmp, ".gitignore"), "wb") as dst:
                dst.write(src.read())
            ex = Exclusa(tmp, ignorecase=rec["ignorecase"], info_exclude=False)
            for path, is_dir, want in rows:
                checked += 1
                bad += ex.is_ignored(path, is_dir=is_dir) != want
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return len(rec["templates"]), checked, bad, rec["git"]


def differential() -> tuple[int, int, int, str]:
    files = checked = bad = 0
    git = ""
    tmp = tempfile.mkdtemp()
    try:
        for name in ("differential_cs.json", "differential_ci.json"):
            with open(os.path.join(DATA, name), encoding="utf-8") as f:
                rec = json.load(f)
            git = rec["git"]
            paths = [(p.encode(), d) for p, d in rec["paths"]]
            for content, verdicts in rec["cases"]:
                files += 1
                with open(os.path.join(tmp, ".gitignore"), "wb") as f:
                    f.write(content.encode("latin-1"))
                ex = Exclusa(tmp, ignorecase=rec["ignorecase"], info_exclude=False)
                if set(verdicts) - {"0", "1"}:
                    raise ValueError("Invalid recorded verdict")
                for (p, d), v in zip(paths, verdicts, strict=True):
                    checked += 1
                    bad += ex.is_ignored(p, is_dir=d) != (v == "1")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return files, checked, bad, git


def dead_negations() -> int:
    with open(os.path.join(DATA, "templates", "Prestashop.gitignore"), "rb") as f:
        return sum(code == "dead-negation" for _, code, _ in lint_bytes(f.read()))


def hostile_timings() -> list[tuple[str, float]]:
    from exclusa import wildmatch

    deep = b"/".join([b"a"] * 300) + b"/c"
    cases = [
        ("(**/)x20 x, path 100 folders deep (git 2.55: 22.6 s in tools/race_git.py)", b"**/" * 20 + b"x",
         b"/".join([b"q"] * 100) + b"/y"),
        ("(a/**/)x24 z, path 60 folders deep (git 2.55: 38.4 s)", b"a/**/" * 24 + b"z", b"/".join([b"a"] * 60) + b"/y"),
        ("(**/)x2000 z, path 300 folders deep", b"**/" * 2000 + b"z", deep),
        ("(*a)x20000, one 40 KB line", b"*a" * 20000, b"a" * 4000),
        ("a/**/ x150 c, every parent of a 300-folder path", None, None),
    ]
    out = []
    for label, pat, text in cases:
        t = time.perf_counter()
        if pat is None:
            tmp = tempfile.mkdtemp()
            try:
                with open(os.path.join(tmp, ".gitignore"), "wb") as f:
                    f.write(b"a/**/" * 150 + b"c\n")
                Exclusa(tmp, ignorecase=False).is_ignored(deep, is_dir=False)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        else:
            wildmatch(pat, text, pathname=True)
        out.append((label, time.perf_counter() - t))
    return out


def count_tests() -> int:
    import unittest

    suite = unittest.defaultTestLoader.discover(os.path.join(HERE, "tests"), top_level_dir=HERE)

    def walk(s):
        for t in s:
            if isinstance(t, unittest.TestSuite):
                yield from walk(t)
            else:
                yield t

    return sum(1 for _ in walk(suite))


def history(document):
    """Read the detail rows rather than copying the grand total into a second file."""
    decisions = lists = runs = 0
    for line in document.splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip("|").replace(",", "").split("|")]
        name = cells[0]
        if name.startswith(("seeds 5", "seeds 6", "seeds 7", "seeds 8", "recorded for the test suite")):
            decisions += int(cells[2])
        elif name.startswith("seeds 9"):
            lists += int(cells[1])
            decisions += int(cells[3])
        elif name.endswith("-latest"):
            decisions += int(cells[2])
            lists += int(cells[3].split()[0])
        elif name in {"git/git", "python/cpython", "nodejs/node", "kubernetes/kubernetes", "torvalds/linux"}:
            decisions += int(cells[3]) + int(cells[4])
        else:
            continue
        runs += 1
    if runs != 15:
        raise ValueError(f"Historical ledger expected 15 rows, found {runs}")
    return decisions, lists


def main() -> int:
    t0 = time.time()
    n_tpl, tpl_checked, tpl_bad, tpl_git = templates()
    d_files, d_checked, d_bad, d_git = differential()
    rows = [
        ("Official GitHub templates (github/gitignore, CC0)", f"{n_tpl} templates, {tpl_checked:,} paths",
         f"{tpl_bad} differences from {tpl_git}"),
        ("Recorded random .gitignore files", f"{d_files:,} files, {d_checked:,} decisions", f"{d_bad} differences from {d_git}"),
        ("Dead '!' rules found by lint in GitHub's Prestashop template", str(dead_negations()), "each confirmed by git"),
        ("Unit tests (python -m unittest)", str(count_tests()), "one command"),
    ]
    print("| What | Size | Result |")
    print("|---|---|---|")
    for r in rows:
        print(f"| {r[0]} | {r[1]} | {r[2]} |")
    print()
    print("| Hostile pattern | exclusa time |")
    print("|---|---|")
    for label, secs in hostile_timings():
        print(f"| {label} | {secs:.2f} s |")
    print(f"\n(verify.py ran in {time.time() - t0:.0f} s)")
    ok = tpl_bad == 0 and d_bad == 0
    if "--check" in sys.argv:
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        ledger = Path(HERE, "TESTING.md").read_text(encoding="utf-8")
        decisions, lists = history(ledger)
        print(f"Historical runs: {decisions:,} decisions and {lists:,} file lists")
        for number in (f"{decisions:,} decisions", f"{lists:,} file lists"):
            if number not in ledger or number not in readme:
                print("Historical total missing:", number)
                ok = False
        for label, size, result in rows:
            if f"| {label} | {size} | {result} |" not in readme:
                print(f"README row differs: {label} | {size} | {result}")
                ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
