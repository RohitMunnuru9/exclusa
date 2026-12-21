"""Prove exclusa against the git on this machine.

    python -m exclusa.prove [--cases N] [--seed S] [--ignorecase]

Each round builds a small random repository on disk (random folders, files and nested
.gitignore files full of tricky patterns), asks ``git check-ignore`` which paths are ignored, asks
exclusa the same question, and compares. Any difference is printed with everything needed to
reproduce it. The cases are generated, so they are not cases we chose.

How git is asked, and why (each rule comes from a way git itself misleads a naive harness):

* plain ``check-ignore`` (no ``-v``): ``-v`` crashes or prints garbage on paths 24+ levels deep;
* real files and folders on disk, queried without a trailing "/": a trailing "/" makes git treat
  the path as a folder even when it is a file;
* system and global git config switched off, ``core.ignorecase`` set explicitly;
* a timeout on every call: git's own matcher can take tens of seconds per path on some "**" patterns.
"""

from __future__ import annotations

import argparse
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

from ._engine import Exclusa

NAMES = [b"a", b"b", b"foo", b"Foo", b"bar", b"x.txt", b"a.log", b"b.LOG", b"dir.yaml", b".env", b".env.example",
         b"keep", b"build", b"node_modules", b"c d", b"#hash", b"!bang", b"z", b"A", b"caf\xc3\xa9", b"x[1]", b"q?"]

PIECES = [b"a", b"b", b"foo", b"bar", b"x", b"z", b"A", b".txt", b".log", b"build", b"keep", b".env", b"e", b"o",
          b"*", b"*", b"**", b"?", b"[ab]", b"[!a]", b"[^a]", b"[a-z]", b"[z-a]", b"[A-Z]", b"[[:digit:]]",
          b"[[:upper:]]", b"[[:alpha:]]", b"[]]", b"[", b"\\", b"\\*", b"\\#", b"\\!", b"\\ ", b" ", b".",
          b"**/**/", b"/**/**/", b"**/**", b"***/", b"/***", b"**\\/", b"\\**/",
          b"/", b"/", b"**/", b"/**", b"/**/", b"[CD]", b"c\\ d", b"[[:foo:]]", b"\xc3\xa9", b"?\xa9"]


def _rand_pattern(rng: random.Random) -> bytes:
    p = b"".join(rng.choice(PIECES) for _ in range(rng.randint(1, 5)))
    roll = rng.random()
    if roll < 0.25:
        p = b"!" + p
    elif roll < 0.30:
        p = b"#" + p
    if rng.random() < 0.15:
        p = b"/" + p
    if rng.random() < 0.20:
        p = p + b"/"
    if rng.random() < 0.05:
        p = p + b"  "
    return p


def _rand_tree(rng: random.Random, depth: int = 0) -> dict:
    tree = {}
    for _ in range(rng.randint(1, 4)):
        name = rng.choice(NAMES)
        if os.name == "nt" and (b"?" in name or name.endswith(b" ")):
            continue
        if depth < 3 and rng.random() < 0.45:
            tree[name] = _rand_tree(rng, depth + 1)
        else:
            tree[name] = None
    return tree


def _materialise(root: bytes, tree: dict, rng: random.Random, paths: list, rel: bytes = b"") -> None:
    for name, sub in tree.items():
        p = os.path.join(root, name)
        r = rel + b"/" + name if rel else name
        if os.path.lexists(p):
            continue  # name collision on a case-insensitive file system
        if sub is None:
            with open(p, "wb"):
                pass
            paths.append(r)
        else:
            os.mkdir(p)
            paths.append(r)
            if rng.random() < 0.5:
                with open(os.path.join(p, b".gitignore"), "wb") as f:
                    f.write(b"\n".join(_rand_pattern(rng) for _ in range(rng.randint(1, 4))) + b"\n")
            _materialise(p, sub, rng, paths, r)


def _git_env(home: str) -> dict:
    # Run in an isolated repository even when called from a Git hook.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, HOME=home, XDG_CONFIG_HOME=home,
               LC_ALL="C", GIT_TERMINAL_PROMPT="0")
    return env


def git_ignored(repo: str, paths: list[bytes], ignorecase: bool, timeout: float = 20.0) -> set[bytes] | None:
    """The subset of ``paths`` git reports as ignored, or None if git gave up (crash or timeout)."""
    env = _git_env(repo)
    cmd = ["git", "-c", f"core.ignorecase={'true' if ignorecase else 'false'}", "-c", "core.excludesFile=" + os.devnull,
           "check-ignore", "--no-index", "-z", "--stdin"]
    try:
        r = subprocess.run(cmd, cwd=repo, input=b"\0".join(paths) + b"\0", capture_output=True, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode not in (0, 1):
        return None
    return {p for p in r.stdout.split(b"\0") if p}


def git_ls_kept(repo: str, ignorecase: bool, timeout: float = 30.0) -> set[bytes] | None:
    """Files `git ls-files --others --exclude-standard` lists: everything untracked and not ignored."""
    cmd = ["git", "-c", f"core.ignorecase={'true' if ignorecase else 'false'}", "-c", "core.excludesFile=" + os.devnull,
           "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard", "-z"]
    try:
        r = subprocess.run(cmd, cwd=repo, capture_output=True, env=_git_env(repo), timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode != 0:
        return None
    return {p for p in r.stdout.split(b"\0") if p}


def run(cases: int, seed: int, ignorecase: bool, verbose: bool = False) -> int:
    if shutil.which("git") is None:
        print("git is not installed: nothing to prove against.")
        return 2
    version = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip()
    rng = random.Random(seed)
    checked = mismatched = gave_up = 0
    walks = walk_bad = 0
    t0 = time.time()
    for case in range(cases):
        tmp = tempfile.mkdtemp(prefix="exclusa-prove-")
        try:
            subprocess.run(["git", "init", "-q", tmp], check=True, env=_git_env(tmp))
            root = os.fsencode(tmp)
            with open(os.path.join(root, b".gitignore"), "wb") as f:
                f.write(b"\n".join(_rand_pattern(rng) for _ in range(rng.randint(1, 6))) + b"\n")
            paths: list[bytes] = []
            _materialise(root, _rand_tree(rng), rng, paths)
            # Empty trees still have a .gitignore to compare in the file list.
            truth = git_ignored(tmp, paths, ignorecase) if paths else set()
            if truth is None:
                gave_up += 1
                continue
            ex = Exclusa(root, ignorecase=ignorecase, info_exclude=False)
            for p in paths:
                ours = ex.is_ignored(p)
                checked += 1
                if ours != (p in truth):
                    mismatched += 1
                    if mismatched <= 20:
                        git_word = "ignored" if p in truth else "not ignored"
                        ours_word = "ignored" if ours else "not ignored"
                        print(f"MISMATCH case {case}: path {p!r}: git says {git_word}, exclusa says {ours_word}")
                        _show_ignore_files(root)
            # The file list (exclusa ls) must equal git's list of untracked, not ignored files.
            kept = git_ls_kept(tmp, ignorecase)
            if kept is None:
                gave_up += 1
            else:
                walks += 1
                ours_kept = {os.fsencode(p) for p in ex.walk()}
                if ours_kept != kept:
                    walk_bad += 1
                    if walk_bad <= 10:
                        print(f"WALK MISMATCH case {case}: only git lists {sorted(kept - ours_kept)!r}, "
                              f"only exclusa lists {sorted(ours_kept - kept)!r}")
                        _show_ignore_files(root)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    secs = time.time() - t0
    print(f"{version}; ignorecase={ignorecase}; seed={seed}")
    print(f"cases: {cases}, paths checked: {checked}, mismatches: {mismatched}, git gave up: {gave_up}, {secs:.1f}s")
    print(f"file lists (ls) compared with git ls-files: {walks}, different: {walk_bad}")
    return 1 if mismatched or walk_bad else 2 if gave_up or not checked else 0


def _show_ignore_files(root: bytes) -> None:
    for dirpath, _, files in os.walk(root):
        if b".git" in dirpath.split(os.sep.encode()):
            continue
        if b".gitignore" in files:
            with open(os.path.join(dirpath, b".gitignore"), "rb") as f:
                print(f"   {os.path.relpath(dirpath, root)!r}/.gitignore = {f.read()!r}")


def matrix_tree(root: bytes) -> list[tuple[bytes, bool]]:
    """A fixed tree of a few hundred paths, every name at the top and under nested folders."""
    rng = random.Random(0)
    names = [n for n in NAMES if not (os.name == "nt" and (b"?" in n or n.endswith(b" ")))]
    made: list[tuple[bytes, bool]] = []
    seen_lower: set[bytes] = set()

    def add(rel: bytes, is_dir: bool) -> bool:
        if rel.lower() in seen_lower:  # case-insensitive file systems cannot hold both
            return False
        full = os.path.join(root, *rel.split(b"/"))
        if is_dir:
            os.makedirs(full, exist_ok=True)
        else:
            open(full, "wb").close()
        seen_lower.add(rel.lower())
        made.append((rel, is_dir))
        return True

    for top in names:
        if rng.random() < 0.6 and add(top, True):
            for mid in rng.sample(names, 9):
                rel = top + b"/" + mid
                if rng.random() < 0.5 and add(rel, True):
                    for leaf in rng.sample(names, 7):
                        if rng.random() < 0.2 and add(rel + b"/" + leaf, True):
                            for deep in rng.sample(names, 3):
                                add(rel + b"/" + leaf + b"/" + deep, False)
                        else:
                            add(rel + b"/" + leaf, False)
                else:
                    add(rel, False)
        else:
            add(top, False)
    return made


def run_matrix(cases: int, seed: int, ignorecase: bool, record: str | None = None, progress: int = 0) -> int:
    """Many random .gitignore files against one fixed tree: millions of decisions per hour."""
    if shutil.which("git") is None:
        print("git is not installed: nothing to prove against.")
        return 2
    version = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip()
    rng = random.Random(seed)
    tmp = tempfile.mkdtemp(prefix="exclusa-matrix-")
    rows = []
    checked = mismatched = gave_up = 0
    t0 = time.time()
    try:
        subprocess.run(["git", "init", "-q", tmp], check=True, env=_git_env(tmp))
        root = os.fsencode(tmp)
        tree = matrix_tree(root)
        paths = [p for p, _ in tree]
        gi = os.path.join(root, b".gitignore")
        for case in range(cases):
            content = b"\n".join(_rand_pattern(rng) for _ in range(rng.randint(1, 4))) + b"\n"
            with open(gi, "wb") as f:
                f.write(content)
            truth = git_ignored(tmp, paths, ignorecase)
            if truth is None:
                gave_up += 1
                continue
            ex = Exclusa(root, ignorecase=ignorecase, info_exclude=False)
            for p, is_dir in tree:
                ours = ex.is_ignored(p, is_dir=is_dir)
                checked += 1
                if ours != (p in truth):
                    mismatched += 1
                    if mismatched <= 20:
                        print(f"MISMATCH: .gitignore={content!r} path={p!r} ({'dir' if is_dir else 'file'}): "
                              f"git={'ignored' if p in truth else 'kept'} exclusa={'ignored' if ours else 'kept'}")
            if record is not None:
                rows.append([content.decode("latin-1"), "".join("1" if p in truth else "0" for p in paths)])
            if progress and (case + 1) % progress == 0:
                print(f"progress: {case + 1} gitignore files, {checked} decisions, {mismatched} mismatches, "
                      f"{gave_up} gave up, {time.time() - t0:.0f}s", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    secs = time.time() - t0
    print(f"{version}; ignorecase={ignorecase}; seed={seed}; matrix of {len(paths)} paths")
    print(f"gitignore files: {cases}, decisions checked: {checked}, mismatches: {mismatched}, "
          f"git gave up: {gave_up}, {secs:.1f}s")
    if record is not None and checked and not gave_up:
        import json

        with open(record, "w", encoding="utf-8") as f:
            json.dump({"git": version, "ignorecase": ignorecase, "seed": seed,
                       "paths": [[p.decode("utf-8"), d] for p, d in tree], "cases": rows}, f)
    return 1 if mismatched else 2 if gave_up or not checked else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m exclusa.prove", description=__doc__.split("\n")[0])
    ap.add_argument("--cases", type=int, default=300, help="random repositories (or .gitignore files with --matrix)")
    ap.add_argument("--seed", type=int, default=2026, help="random seed, so a run can be repeated exactly")
    ap.add_argument("--ignorecase", action="store_true", help="compare with core.ignorecase=true")
    ap.add_argument("--matrix", action="store_true", help="one fixed tree, many random .gitignore files (much faster)")
    ap.add_argument("--record", help="with --matrix: save git's answers to this JSON file")
    ap.add_argument("--progress", type=int, default=0, help="with --matrix: print a progress line every N files")
    a = ap.parse_args(argv)
    if a.cases <= 0:
        ap.error("--cases must be positive")
    if a.record and not a.matrix:
        ap.error("--record requires --matrix")
    if a.matrix:
        return run_matrix(a.cases, a.seed, a.ignorecase, a.record, a.progress)
    return run(a.cases, a.seed, a.ignorecase)


if __name__ == "__main__":
    sys.exit(main())
