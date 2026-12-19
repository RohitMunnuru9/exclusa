"""Check exclusa against git on the real .gitignore files of large open-source repositories.

    python tools/real_repos.py [owner/name ...]      default: git/git python/cpython nodejs/node
                                                      kubernetes/kubernetes torvalds/linux

For each repository this downloads only the file list and the .gitignore files (a blob-less
shallow clone, so even Linux is a few megabytes), rebuilds the folder tree with empty files and
the real .gitignore contents in a fresh repository, and then asks both git (`check-ignore
--no-index`) and exclusa about every file and folder. Nothing from those repositories is stored
in this project; only the counts are reported.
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
from exclusa.prove import _git_env, git_ignored  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from record_templates import probes  # noqa: E402

DEFAULT = ["git/git", "python/cpython", "nodejs/node", "kubernetes/kubernetes", "torvalds/linux"]


def git(*args: str, cwd: str | None = None, data: bool = False):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True, env=_git_env(cwd or "."))
    return r.stdout if data else r.stdout.decode("utf-8", "surrogateescape")


def check(repo: str) -> dict:
    work = tempfile.mkdtemp(prefix="exclusa-real-")
    try:
        src = os.path.join(work, "src")
        t0 = time.time()
        git("clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", f"https://github.com/{repo}.git", src)
        commit = git("rev-parse", "HEAD", cwd=src).strip()
        listing = git("ls-tree", "-r", "-z", "HEAD", cwd=src, data=True)
        entries = []
        for rec in listing.split(b"\0"):
            if not rec:
                continue
            meta, path = rec.split(b"\t", 1)
            mode, kind, blob = meta.split()
            if kind == b"blob":
                entries.append((path, mode, blob))
        out = os.path.join(work, "tree")
        os.makedirs(out)
        git("init", "-q", out)
        out_b = os.fsencode(out)
        made: list[tuple[bytes, bool]] = []
        dirs: set[bytes] = set()
        seen_lower: set[bytes] = set()
        skipped = 0
        gitignores = 0
        for path, mode, blob in entries:
            if mode in (b"120000", b"160000"):
                skipped += 1  # symbolic links and submodules: left out
                continue
            low = path.lower()
            if low in seen_lower:
                skipped += 1  # a case-insensitive file system cannot hold both names
                continue
            parts = path.split(b"/")
            ok = True
            for k in range(1, len(parts)):
                d = b"/".join(parts[:k])
                if d not in dirs:
                    full = os.path.join(out_b, *d.split(b"/"))
                    try:
                        os.makedirs(full, exist_ok=True)
                    except (OSError, ValueError, UnicodeError):
                        ok = False
                        break
                    dirs.add(d)
                    seen_lower.add(d.lower())
                    made.append((d, True))
            if not ok:
                skipped += 1
                continue
            full = os.path.join(out_b, *parts)
            try:
                with open(full, "wb") as f:
                    if parts[-1] == b".gitignore":
                        f.write(git("cat-file", "blob", blob.decode(), cwd=src, data=True))
                        gitignores += 1
            except (OSError, ValueError, UnicodeError):
                skipped += 1
                continue
            seen_lower.add(low)
            made.append((path, False))
        # Probe files next to every real .gitignore, derived from its own patterns, so the rules are
        # really exercised (in a fresh checkout almost nothing is ignored).
        n_real = len(made)
        for path, _ in list(made):
            if path.endswith(b"/.gitignore") or path == b".gitignore":
                folder = path[: -len(b".gitignore")]
                with open(os.path.join(out_b, *path.split(b"/")), "rb") as f:
                    content = f.read().decode("utf-8", "replace")
                for probe in probes(content):
                    rel = folder + probe.encode("utf-8")
                    parts = rel.split(b"/")
                    ok = True
                    for k in range(1, len(parts) + 1):
                        sub = b"/".join(parts[:k])
                        last = k == len(parts)
                        if sub in dirs and not last:
                            continue
                        if sub.lower() in seen_lower:
                            ok = sub in dirs and not last
                            if not ok:
                                break
                            continue
                        full = os.path.join(out_b, *parts[:k])
                        try:
                            if last:
                                open(full, "wb").close()
                            else:
                                os.mkdir(full)
                                dirs.add(sub)
                        except (OSError, ValueError, UnicodeError):
                            ok = False
                            break
                        seen_lower.add(sub.lower())
                        made.append((sub, not last))
        paths = [p for p, _ in made]
        truth = set()
        for i in range(0, len(paths), 20000):
            got = git_ignored(out, paths[i : i + 20000], ignorecase=False, timeout=600)
            if got is None:
                raise RuntimeError("git gave up")
            truth |= got
        ex = Exclusa(out, ignorecase=False, info_exclude=False)
        bad = [p for p, d in made if ex.is_ignored(p, is_dir=d) != (p in truth)]
        return {"repo": repo, "commit": commit[:12], "gitignores": gitignores, "paths": len(made), "real": n_real,
                "ignored": len(truth), "mismatches": len(bad), "examples": bad[:5], "skipped": skipped,
                "seconds": round(time.time() - t0)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    repos = sys.argv[1:] or DEFAULT
    print(subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip())
    print("| Repository | Commit | .gitignore files | Real files and folders | Plus probes | Ignored by git | Mismatches |")
    print("|---|---|---|---|---|---|---|")
    total_bad = 0
    for repo in repos:
        r = check(repo)
        total_bad += r["mismatches"]
        print(f"| {r['repo']} | {r['commit']} | {r['gitignores']} | {r['real']:,} | {r['paths'] - r['real']:,} | "
              f"{r['ignored']:,} | {r['mismatches']} |", flush=True)
        if r["examples"]:
            print("   examples:", r["examples"], flush=True)
        print(f"   ({r['skipped']} entries left out: links, submodules, case collisions; {r['seconds']} s)", flush=True)
    return 1 if total_bad else 0


if __name__ == "__main__":
    sys.exit(main())
