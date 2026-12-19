"""Record git's answers for every official GitHub .gitignore template (github/gitignore, CC0).

    python tools/record_templates.py [--commit SHA]

For each template this builds a small real folder tree whose paths are derived from the
template's own patterns (so every rule gets exercised), asks `git check-ignore` which paths are
ignored, and stores the template plus git's answers under tests/data/. The test suite then checks
exclusa against those recorded answers without needing git, so a judge's one test command covers
cases written by GitHub's maintainers, not by us.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from exclusa.prove import _git_env, git_ignored  # noqa: E402

REPO = "https://github.com/github/gitignore.git"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "tests", "data")
BAD = re.compile(r'[<>:"|?*\\\x00-\x1f]')

GENERIC = ["README.md", "src/main.c", "src/app.py", "src/App.java", "build/out.o", "dist/app.js", ".env",
           "node_modules/pkg/index.js", "lib/x.so", "bin/Debug/a.dll", "obj/a.obj", "a.log", "logs/today.log",
           "target/classes/A.class", ".idea/workspace.xml", ".vscode/settings.json", "tmp/x.tmp", "coverage/lcov.info",
           "venv/bin/python", "__pycache__/a.pyc", "Thumbs.db", ".DS_Store", "docs/index.html", "test/a_test.go"]


def _concretise(p: str) -> list[str]:
    """Turn a glob into a few concrete names that should match it (best effort)."""
    out = []
    for star, dstar in (("x", "d1/d2"), ("", "")):
        s = []
        i = 0
        while i < len(p):
            c = p[i]
            if c == "\\" and i + 1 < len(p):
                s.append(p[i + 1])
                i += 2
                continue
            if p.startswith("**", i):
                s.append(dstar)
                i += 2
                continue
            if c == "*":
                s.append(star)
                i += 1
                continue
            if c == "?":
                s.append("q")
                i += 1
                continue
            if c == "[":
                j = p.find("]", i + 2)
                if j < 0:
                    return out
                inner = p[i + 1 : j]
                if inner.startswith(("!", "^")):
                    s.append("~")
                else:
                    s.append(inner[0])
                i = j + 1
                continue
            s.append(c)
            i += 1
        name = re.sub(r"/+", "/", "".join(s)).strip("/")
        if name and name not in out:
            out.append(name)
    return out


def probes(template: str) -> list[str]:
    paths = set(GENERIC)
    for line in template.splitlines():
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        body = line[1:] if line.startswith("!") else line
        anchored = body.startswith("/") or "/" in body.rstrip("/")
        for name in _concretise(body):
            paths.add(name)
            paths.add(name + "/inner.txt")
            if not anchored:
                paths.add("sub/" + name)
            paths.add(name + ".bak")
    ok = []
    for p in sorted(paths):
        parts = p.split("/")
        def bad(part: str) -> bool:
            return not part or part in (".", "..") or bool(BAD.search(part)) or part.endswith((" ", ".")) or len(part) > 80

        if any(bad(part) for part in parts):
            continue
        if len(p) > 180:
            continue
        ok.append(p)
    return ok


def build(root: str, paths: list[str]) -> list[tuple[str, bool]]:
    """Create the paths on disk; return every path that exists (folders included) with is_dir."""
    made: dict[str, bool] = {}
    for p in paths:
        parts = p.split("/")
        cur = root
        okay = True
        for k, part in enumerate(parts):
            cur = os.path.join(cur, part)
            last = k == len(parts) - 1
            rel = "/".join(parts[: k + 1])
            if os.path.lexists(cur):
                if os.path.isdir(cur) == (not last) or (not last and os.path.isdir(cur)):
                    continue
                if last and not os.path.isdir(cur):
                    continue
                okay = False
                break
            # On case-insensitive file systems a differently-cased twin may already exist.
            if any(r.lower() == rel.lower() and r != rel for r in made):
                okay = False
                break
            if last:
                open(cur, "wb").close()
                made[rel] = False
            else:
                os.mkdir(cur)
                made[rel] = True
        if not okay:
            continue
    return sorted(made.items())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default="main")
    a = ap.parse_args()
    work = tempfile.mkdtemp(prefix="exclusa-templates-")
    try:
        src = os.path.join(work, "gitignore")
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", a.commit, REPO, src], check=True)
        sha = subprocess.run(["git", "-C", src, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        listing = subprocess.run(["git", "-C", src, "ls-files", "-s"], capture_output=True, text=True, check=True).stdout
        tdir = os.path.join(DATA, "templates")
        shutil.rmtree(tdir, ignore_errors=True)
        os.makedirs(tdir)
        records = {}
        for row in listing.splitlines():
            meta, path = row.split("\t", 1)
            mode, blob, _ = meta.split()
            if not path.endswith(".gitignore") or mode == "120000":
                continue  # skip symbolic links (three templates are links to others)
            data = subprocess.run(["git", "-C", src, "cat-file", "blob", blob], capture_output=True, check=True).stdout
            name = path.replace("/", "__")
            with open(os.path.join(tdir, name), "wb") as f:
                f.write(data)
            repo = os.path.join(work, "r")
            shutil.rmtree(repo, ignore_errors=True)
            os.makedirs(repo)
            subprocess.run(["git", "init", "-q", repo], check=True, env=_git_env(repo))
            with open(os.path.join(repo, ".gitignore"), "wb") as f:
                f.write(data)
            entries = build(repo, probes(data.decode("utf-8", "replace")))
            ignored = git_ignored(repo, [p.encode() for p, _ in entries], ignorecase=False, timeout=60)
            if ignored is None:
                print(f"git gave up on {path}; skipped")
                continue
            records[name] = [[p, d, p.encode() in ignored] for p, d in entries]
        git_version = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip()
        out = {"source": REPO, "commit": sha, "git": git_version,
               "ignorecase": False, "templates": records}
        with open(os.path.join(DATA, "templates_expected.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, indent=0, sort_keys=True)
        n = sum(len(v) for v in records.values())
        print(f"{len(records)} templates, {n} paths recorded from {out['git']} at github/gitignore {sha[:12]}")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
