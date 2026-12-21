"""Checks before submitting, built from the ways past hackathon entries broke.

    python tools/presubmit.py [--fresh-clone URL]

* every file and folder the README mentions exists;
* no placeholder text is left (TODO, VIDEO_ID, "coming soon", ...);
* no secrets (keys, tokens, private keys) and no junk files are committed;
* no source line is longer than 130 characters (packed lines count against you);
* the README fixture table and ledger totals agree with verify.py (verify.py --check);
* with --fresh-clone: clone the public repository into a temporary folder and run the test command there.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tracked() -> list[str]:
    out = subprocess.run(["git", "-C", HERE, "ls-files"], capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if p]


def main() -> int:
    problems = []
    files = tracked()
    readme = open(os.path.join(HERE, "README.md"), encoding="utf-8").read()

    links = set(re.findall(r"\]\(([^)#]+)\)", readme))
    named = set(re.findall(r"`((?:exclusa|tests|tools)/[\w./-]*|[\w-]+\.(?:py|md))`", readme))
    for ref in sorted(links | named):
        if ref.startswith("http"):
            continue
        if not os.path.exists(os.path.join(HERE, ref)):
            problems.append(f"README mentions {ref}, which does not exist")

    placeholder = re.compile(r"\b(TODO|FIXME|XXX|VIDEO_ID|coming soon|lorem ipsum|work in progress)\b", re.I)
    secret = re.compile(r"(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
    for f in files:
        if f.startswith("tests/data/"):
            continue  # recorded data and third-party templates
        full = os.path.join(HERE, f)
        if f.endswith((".pyc", ".exe", ".dll", ".class", ".zip")) or "__pycache__" in f:
            problems.append(f"junk file committed: {f}")
            continue
        try:
            text = open(full, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        if f != "tools/presubmit.py":
            for m in placeholder.finditer(text):
                problems.append(f"{f}: placeholder text {m.group(0)!r}")
            if secret.search(text):
                problems.append(f"{f}: something that looks like a secret")
        if f.endswith(".py"):
            for n, line in enumerate(text.splitlines(), 1):
                if len(line) > 130:
                    problems.append(f"{f}:{n}: line of {len(line)} characters")

    r = subprocess.run([sys.executable, os.path.join(HERE, "verify.py"), "--check"], capture_output=True, text=True, cwd=HERE)
    if r.returncode != 0:
        problems.append("verify.py --check failed:\n" + r.stdout[-1500:])

    if "--fresh-clone" in sys.argv:
        url = sys.argv[sys.argv.index("--fresh-clone") + 1]
        tmp = tempfile.mkdtemp(prefix="exclusa-fresh-")
        try:
            subprocess.run(["git", "clone", "-q", url, tmp], check=True)
            t = subprocess.run([sys.executable, "-m", "unittest"], cwd=tmp, capture_output=True, text=True)
            tail = (t.stderr or t.stdout).strip().splitlines()[-3:]
            print("fresh clone test run:", " | ".join(tail))
            if t.returncode != 0:
                problems.append("tests fail in a fresh clone")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    for p in problems:
        print("PROBLEM:", p)
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
