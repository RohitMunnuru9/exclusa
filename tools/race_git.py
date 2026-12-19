"""Time git and exclusa on hostile patterns; whenever git finishes, the answers must agree.

    python tools/race_git.py

Git's matcher backtracks, so some "**" patterns make it slow down sharply as they grow. Each
race writes the pattern to a fresh repository, creates the path on disk, and times
`git check-ignore -q` (stopped after 120 s) against exclusa.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from exclusa import Exclusa  # noqa: E402
from exclusa.prove import _git_env  # noqa: E402

RACES = [
    ("(**/)x16 x, path 100 folders deep", b"**/" * 16 + b"x", "/".join(["q"] * 100) + "/y"),
    ("(**/)x20 x, path 100 folders deep", b"**/" * 20 + b"x", "/".join(["q"] * 100) + "/y"),
    ("(a/**/)x20 z, path 60 folders deep", b"a/**/" * 20 + b"z", "/".join(["a"] * 60) + "/y"),
    ("(a/**/)x24 z, path 60 folders deep", b"a/**/" * 24 + b"z", "/".join(["a"] * 60) + "/y"),
]


def race(label: str, pattern: bytes, path: str, limit: float = 120.0) -> None:
    tmp = tempfile.mkdtemp(prefix="exclusa-race-")
    try:
        subprocess.run(["git", "init", "-q", tmp], check=True, env=_git_env(tmp))
        with open(os.path.join(tmp, ".gitignore"), "wb") as f:
            f.write(pattern + b"\n")
        full = os.path.join(tmp, *path.split("/"))
        os.makedirs(os.path.dirname(full) or tmp, exist_ok=True)
        open(full, "wb").close()

        t = time.perf_counter()
        ours = Exclusa(tmp, ignorecase=False).is_ignored(path)
        ours_t = time.perf_counter() - t

        cmd = ["git", "-c", "core.ignorecase=false", "check-ignore", "--no-index", "-q", path]
        t = time.perf_counter()
        try:
            r = subprocess.run(cmd, cwd=tmp, env=_git_env(tmp), capture_output=True, timeout=limit)
            git_t = time.perf_counter() - t
            git = {0: True, 1: False}.get(r.returncode)
            if git is None:
                verdict = f"git failed (exit code {r.returncode}); exclusa answered {'ignored' if ours else 'not ignored'}"
            else:
                verdict = "same answer" if git == ours else "DIFFERENT"
            print(f"{label:38} git {git_t:8.2f} s   exclusa {ours_t:6.3f} s   {verdict}")
        except subprocess.TimeoutExpired:
            print(f"{label:38} git stopped after {limit:.0f} s   exclusa {ours_t:6.3f} s")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    print(subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip())
    for race_args in RACES:
        race(*race_args)
