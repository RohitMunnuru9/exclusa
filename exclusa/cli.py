"""Command line: python -m exclusa <command> ...

    check PATH...        like `git check-ignore -v`: print the rule that ignores each path
    ls [FOLDER]          list the files git would not ignore, without needing git
    explain PATH         say, step by step, why a path is or is not ignored
    lint [FILE]          find lines that silently do nothing (default: ./.gitignore)
    try PATTERN PATH     test one pattern against one path, side by side with your git

Exit codes follow git check-ignore: 0 = something is ignored, 1 = nothing is ignored,
128 = error. `lint` exits 1 when it finds problems.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

from ._engine import Decision, Error, Exclusa
from ._lint import lint_bytes


def _out(text: str) -> None:
    try:
        sys.stdout.write(text + "\n")
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "utf-8"
        sys.stdout.write(text.encode(enc, "backslashreplace").decode(enc) + "\n")


def _explain(d: Decision) -> list[str]:
    lines = []
    if d.rule is None:
        lines.append(f"{d.path}: NOT ignored. No rule in any ignore file matches it.")
        return lines
    rule = d.rule.describe()
    if d.via_parent:
        lines.append(f"{d.path}: IGNORED, because its folder '{d.via_parent}/' is excluded by {rule}")
        lines.append(f"  git never looks inside an excluded folder, so nothing below '{d.via_parent}/' can be re-included.")
        for s in d.shadowed:
            lines.append(f"  Your rule {s.describe()} matches this path but has no effect for that reason.")
        if d.shadowed:
            lines.append(f"  Fix: exclude the folder's contents instead, e.g. '{d.via_parent}/*'. "
                         "Keep every parent of the exception visible.")
    elif d.rule.negative:
        lines.append(f"{d.path}: NOT ignored. The last matching rule is a '!' rule: {rule}")
    else:
        lines.append(f"{d.path}: IGNORED by {rule}")
    return lines


def _try(pattern: str, path: str, ignorecase: bool) -> int:
    tmp = tempfile.mkdtemp(prefix="exclusa-try-")
    try:
        root = os.fsencode(tmp)
        with open(os.path.join(root, b".gitignore"), "wb") as f:
            f.write(os.fsencode(pattern) + b"\n")
        # check-ignore --no-index accepts hypothetical paths. Never create a user-named file.
        engine = Exclusa(root, ignorecase=ignorecase, info_exclude=False)
        rel, is_dir = engine.normalize(path)
        if b".git" in rel.lower().split(b"/"):
            raise Error("try expects a working-tree path outside .git")
        ours = engine.decide(rel, is_dir=is_dir)
        if is_dir:
            rel += b"/"
        _out(f"exclusa: {'IGNORED' if ours.ignored else 'not ignored'}")
        if shutil.which("git"):
            from .prove import _git_env, git_ignored
            subprocess.run(["git", "init", "-q", tmp], check=True, capture_output=True, env=_git_env(tmp), timeout=20)
            truth = git_ignored(tmp, [rel], ignorecase)
            if truth is None:
                _out("git:     gave up (crashed or took too long)")
                return 128
            else:
                g = rel in truth
                _out(f"git:     {'IGNORED' if g else 'not ignored'}  ({'same answer' if g == ours.ignored else 'DIFFERENT'})")
        else:
            _out("git:     not installed, cannot compare")
        return 0 if ours.ignored else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m exclusa",
                                 description="Explain Git ignore rules for untracked paths.",
                                 epilog="examples:\n"
                                        "  python -m exclusa explain config/.env.example\n"
                                        "  python -m exclusa try 'foo**/bar' foobar\n"
                                        "  python -m exclusa lint .gitignore\n"
                                        "  git ls-files | python -m exclusa check --stdin",
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".", help="top of the working tree (default: current folder)")
    ap.add_argument("--ignorecase", choices=["true", "false"], help="core.ignorecase (default: true on Windows/macOS)")
    ap.add_argument("--excludes-file", help="core.excludesFile to read as well")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="print the rule that ignores each path")
    c.add_argument("paths", nargs="*", help="paths relative to the root (a trailing / means a folder)")
    c.add_argument("--stdin", action="store_true", help="read paths from standard input, one per line")
    c.add_argument("-n", "--non-matching", action="store_true", help="also show paths that are not ignored")
    ls = sub.add_parser("ls", help="list files git would not ignore")
    ls.add_argument("folder", nargs="?", default=".")
    e = sub.add_parser("explain", help="why a path is or is not ignored")
    e.add_argument("paths", nargs="+")
    li = sub.add_parser("lint", help="find lines that silently do nothing")
    li.add_argument("files", nargs="*", default=[".gitignore"])
    t = sub.add_parser("try", help="test one pattern against one path, next to your git")
    t.add_argument("pattern")
    t.add_argument("path")
    replay = sub.add_parser("replay", help="recompute a playground report and check both sides with Git")
    replay.add_argument("report")
    a = ap.parse_args(argv)
    ic = None if a.ignorecase is None else a.ignorecase == "true"
    ic_effective = (sys.platform in ("win32", "darwin")) if ic is None else ic  # the same default as Exclusa

    try:
        if a.cmd == "replay":
            from pathlib import Path
            from .lab import replay
            _out(replay(Path(a.report)))
            return 0
        if a.cmd == "try":
            return _try(a.pattern, a.path, ic_effective)
        if a.cmd == "lint":
            found = 0
            for name in a.files:
                try:
                    with open(name, "rb") as f:
                        data = f.read()
                except OSError as exc:
                    raise Error(f"cannot read {name}: {exc.strerror}") from None
                for lineno, code, msg in lint_bytes(data, ignorecase=ic_effective):
                    found += 1
                    _out(f"{name}:{lineno}: [{code}] {msg}" if lineno else f"{name}: [{code}] {msg}")
            if not found:
                _out("no problems found")
            return 1 if found else 0
        ex = Exclusa(a.root, ignorecase=ic, excludes_file=a.excludes_file)
        if a.cmd == "ls":
            for p in sorted(ex.walk(a.folder)):
                _out(p)
            for w in ex.warnings:
                print(f"warning: {w}", file=sys.stderr)
            return 0
        if a.cmd == "explain":
            for p in a.paths:
                for line in _explain(ex.decide(p)):
                    _out(line)
            return 0
        paths = list(a.paths)
        if a.stdin:
            paths += [line.rstrip("\r\n") for line in sys.stdin if line.strip()]
        if not paths:
            raise Error("no paths given")
        any_ignored = False
        for p in paths:
            d = ex.decide(p)
            any_ignored |= d.ignored
            if d.ignored:
                _out(f"{d.rule.describe()}\t{p}")
            elif a.non_matching:
                _out(f"::\t{p}" if d.rule is None else f"{d.rule.describe()}\t{p}")
        for w in ex.warnings:
            print(f"warning: {w}", file=sys.stderr)
        return 0 if any_ignored else 1
    except (Error, subprocess.SubprocessError, UnicodeError) as exc:
        print(f"exclusa: error: {exc}", file=sys.stderr)
        return 128
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        return 0
