"""Check the expected answers in tests/test_hostile.py against the git on this machine.

    python tools/check_hostile_expectations.py

A test is only as good as its expected values; this makes sure ours are git's.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from exclusa.prove import _git_env, git_ignored  # noqa: E402
from tests.test_hostile import EMPTY, MALFORMED  # noqa: E402


def main() -> int:
    bad = 0
    total = 0
    for gi, cases in EMPTY + MALFORMED:
        tmp = tempfile.mkdtemp(prefix="exclusa-expect-")
        try:
            subprocess.run(["git", "init", "-q", tmp], check=True, env=_git_env(tmp))
            with open(os.path.join(tmp, ".gitignore"), "wb") as f:
                f.write(gi)
            paths = []
            for p in cases:
                full = os.path.join(tmp, *p.rstrip("/").split("/"))
                if p.endswith("/"):
                    os.makedirs(full, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    open(full, "wb").close()
                paths.append(os.fsencode(p.rstrip("/")))
            ignored = git_ignored(tmp, paths, ignorecase=False)
            for p, want in cases.items():
                total += 1
                got = os.fsencode(p.rstrip("/")) in ignored
                if got != want:
                    bad += 1
                    print(f"WRONG EXPECTATION: gitignore={gi!r} path={p!r}: test says {want}, git says {got}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"{total} expectations checked against git, {bad} wrong")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
