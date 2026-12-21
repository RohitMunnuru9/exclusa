"""Exhaust every short glob in a finite alphabet against untracked virtual files."""
import argparse
import itertools
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from exclusa import Exclusa
from exclusa.prove import _git_env, git_ignored


def words(symbols, length):
    for size in range(1, length + 1):
        for chars in itertools.product(symbols, repeat=size):
            yield bytes(chars)


def run(depth, width, fold):
    # Each folder has one rule. Batch queries across folders to avoid a process per rule.
    patterns = iter(words(b"ab*?[]", depth))
    names = list(words(b"aB" if fold else b"ab", width))
    checked = errors = count = 0
    print(subprocess.check_output(["git", "--version"], text=True).strip(), flush=True)
    with tempfile.TemporaryDirectory() as root:
        subprocess.run(["git", "init", "-q"], cwd=root, env=_git_env(root), check=True)
        while batch := list(itertools.islice(patterns, 32)):
            paths = []
            for i, rule in enumerate(batch):
                folder = Path(root, str(i))
                folder.mkdir(exist_ok=True)
                (folder / ".gitignore").write_bytes(rule + b"\n")
                paths.extend(str(i).encode() + b"/" + name for name in names)
            truth = git_ignored(root, paths, fold, timeout=90)
            if truth is None:
                raise RuntimeError(f"git failed after {checked} checks")
            engine = Exclusa(root, ignorecase=fold, info_exclude=False)
            for path in paths:
                if engine.is_ignored(path, is_dir=False) != (path in truth):
                    errors += 1
                    if errors <= 10:
                        print("Mismatch", batch[int(path.split(b"/")[0])], path, path in truth, flush=True)
            count += len(batch)
            checked += len(paths)
            if count % 512 == 0:
                print(count, checked, errors, flush=True)
    print(f"ignorecase={fold}, patterns={count}, names={len(names)}, decisions={checked}, differences={errors}")
    return int(errors != 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depth", type=int, choices=range(1, 7), default=4)
    parser.add_argument("--width", type=int, choices=range(1, 11), default=6)
    parser.add_argument("--ignorecase", action="store_true")
    args = parser.parse_args()
    sys.exit(run(args.depth, args.width, args.ignorecase))
