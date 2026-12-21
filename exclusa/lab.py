"""Search for ignore-rule edits and distinguishing paths. Replay a JSON report against Git."""
import argparse
import difflib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from . import Error
from .preview import preview


def _literal(path):
    escaped = "".join("\\" + c if c in "*?[] " else c for c in path.rstrip("/"))
    return "/" + escaped + ("/" if path.endswith("/") else "")


def _edits(text, rows, targets):
    """Try local rewrites first, then exact path rules and a combined fallback."""
    lines = text.split("\n")
    extra = []
    for i, rule in enumerate(lines[:48]):
        if "/*/" in rule and not rule.startswith("#"):
            yield "\n".join(lines[:i] + [rule.replace("/*/", "/**/")] + lines[i+1:])
    for row, goal in zip(rows, targets, strict=True):
        if row["ignored"] == goal:
            continue
        path = row["path"]
        if row["line"]:
            i = row["line"] - 1
            rule = lines[i]
            replacements = []
            if rule.endswith("/") and row["parent"]:
                replacements.append(rule + "*")
                if "/" not in rule[:-1]:
                    replacements.append("**/" + rule + "*")
            if "/*/" in rule:
                replacements.append(rule.replace("/*/", "/**/"))
            if "?" in rule:
                replacements.append(rule.replace("?", "??", 1))
            if rule in lines[:i]:
                yield "\n".join(lines[:i] + lines[i+1:])
            for replacement in replacements:
                yield "\n".join(lines[:i] + [replacement] + lines[i+1:])
        if not goal and row["parent"]:
            parts = path.rstrip("/").split("/")
            for depth in range(len(row["parent"].split("/")), len(parts)):
                parent = _literal("/".join(parts[:depth]))
                for item in ["!" + parent + "/", parent + "/*"]:
                    if item not in extra:
                        extra.append(item)
        extra.append(("" if goal else "!") + _literal(path))
    if extra:
        yield text + ("" if not text or text.endswith("\n") else "\n") + "\n".join(extra)


def _probes(a, b, paths):
    """Generate bounded examples from literals, glob segments, siblings and nested folders."""
    names = {"a", "x", ".env", "a.log", "x.tmp", "README.md", "a/b", "a/b/c"}
    for line in (a + "\n" + b).splitlines()[:96]:
        if not line or line.startswith("#"):
            continue
        rule = line.removeprefix("!").strip("/")
        for star in ("", "a", "a/b"):
            probe = re.sub(r"\[[^]]+\]", lambda m: m[0][1], rule)
            probe = probe.replace("**/", star + "/" if star else "")
            probe = probe.replace("*", star).replace("?", "a").replace("\\", "")
            probe = "/".join(s for s in probe.split("/") if s and s not in (".", "..", ".git"))
            if probe and len(probe) <= 200 and ":" not in probe:
                names.update([probe, probe + "/a", "a/" + probe, probe.swapcase()])
    for p in paths:
        names.add(p.rpartition("/")[0] + "/a" if "/" in p else "a")
    # Do not invent descendants of a user-specified file.
    files = {p for p in paths if not p.endswith("/")}
    names = {p for p in names if not any(p.startswith(f + "/") for f in files)}
    order = lambda p: (len(p.encode()), p)
    return sorted(set(paths).union(sorted(names, key=order)[:256]), key=order)


def analyze(a, paths, *, b=None, goals=None, fold=False):
    """A goal of True means ignored. No claim is made outside the tested paths."""
    if not 1 <= len(paths) <= 40 or any(not isinstance(p, str) or not p for p in paths):
        raise Error("Enter 1 to 40 nonempty paths.")
    if any(len(p) > 512 or ":" in p or "\0" in p or
           any(c.lower() in ("", ".", "..", ".git") for c in p.rstrip("/").split("/")) for p in paths):
        raise Error("Use clean relative paths up to 512 characters, outside .git.")
    if type(fold) is not bool or (goals is None) == (b is None):
        raise Error("Supply either target decisions or a second rule set.")
    if any(len(t) > 4096 or "\0" in t for t in (a, b or "")):
        raise Error("Use up to 4,096 characters per rule set without NUL bytes.")
    before = preview(a, paths, ignorecase=fold)
    attempts = 0
    rounds = []
    if goals is not None:
        if len(goals) != len(paths) or any(type(g) is not bool for g in goals):
            raise Error("Choose one target for each path.")
        choices = dict.fromkeys([a, *_edits(a, before, goals)])
        valid = []
        for candidate in choices:
            if len(candidate) > 4096:
                continue
            attempts += 1
            rows = preview(candidate, paths, ignorecase=fold)
            if [d["ignored"] for d in rows] == goals:
                valid.append(candidate)
        if not valid:
            raise Error("No tested edit satisfies every target. Check conflicting paths or simplify the rules.")
        probes = _probes(a, "\n".join(valid), paths)
        def decisions(text, names):
            return [row["ignored"] for row in preview(text, names, ignorecase=fold)]

        def cost(text):
            diff = difflib.unified_diff(a.split("\n"), text.split("\n"))
            return sum(line.startswith(("+", "-")) for line in diff), len(text)

        original = decisions(a, probes)
        remaining = sorted(valid, key=cost)
        b = remaining[0]
        for _ in range(6):
            trial = decisions(b, probes)
            leaks = [p for p, x, y in zip(probes, original, trial) if x != y and p not in paths]
            if not leaks:
                break
            witness = leaks[0]
            # Shrink by deleting one character at a time, retaining the discrepancy.
            budget = 64
            while budget:
                for i in range(len(witness)):
                    budget -= 1
                    p = witness[:i] + witness[i+1:]
                    if (p and p not in paths and not p.endswith("/") and
                            all(c.lower() not in ("", ".", "..", ".git") for c in p.split("/")) and
                            not any(p.startswith(f + "/") for f in paths) and
                            decisions(a, [p]) != decisions(b, [p])):
                        witness = p
                        break
                    if not budget:
                        break
                else:
                    break
            wanted = decisions(a, [witness])
            # Prior witnesses remain constraints because we only filter survivors.
            survivors = [t for t in remaining if decisions(t, [witness]) == wanted]
            def spill(t):
                return sum(x != y and p not in paths for p, x, y in zip(probes, original, decisions(t, probes)))
            next_best = min(survivors, key=spill, default=None)
            accepted = next_best is not None and spill(next_best) <= len(leaks)
            rounds.append(dict(candidate=b, witness=witness, original=wanted[0], refined=accepted))
            if not accepted:
                break
            remaining, b = survivors, next_best
    else:
        probes = _probes(a, b, paths)
    left, right = [preview(text, probes, ignorecase=fold) for text in (a, b)]
    checks = [{"path": p, "before": x["ignored"], "after": y["ignored"],
               "lineA": x["line"], "lineB": y["line"]} for p, x, y in zip(probes, left, right, strict=True)]
    changed = [r for r in checks if r["before"] != r["after"]]
    diff = list(difflib.unified_diff(a.split("\n"), b.split("\n"), "before", "after", lineterm=""))
    return dict(format="exclusa-1", rulesA=a, rulesB=b, paths=paths, goals=goals, ignorecase=fold,
                checks=checks, changed=changed, diff=diff, candidates=attempts, rounds=rounds,
                scope="Root rules only. True means ignored. Shortest by UTF-8 byte length among tested paths.")


def verify(report):
    """Independently verify both columns. User paths are stdin data, never disk destinations."""
    from .prove import _git_env, git_ignored

    if report["format"] != "exclusa-1":
        raise Error("Unknown report format.")
    options = {"goals": report["goals"]} if report["goals"] is not None else {"b": report["rulesB"]}
    replay = analyze(report["rulesA"], report["paths"], fold=report["ignorecase"], **options)
    if any(report[k] != value for k, value in replay.items()):
        raise Error("Report differs from a fresh analysis. Check the file and exclusa version.")
    rows = report["checks"]
    if not 1 <= len(rows) <= 296 or type(report["ignorecase"]) is not bool:
        raise Error("Invalid comparison size or case mode.")
    names = [r["path"].encode() for r in rows]
    if any(not p or b"\0" in p or len(p) > 2048 for p in names):
        raise Error("Invalid query.")
    goals = report["goals"]
    if goals is not None:
        answers = {r["path"]: r["after"] for r in rows}
        if [answers[p] for p in report["paths"]] != goals:
            raise Error("Target decisions differ from the report.")
    with tempfile.TemporaryDirectory() as root:
        subprocess.run(["git", "init", "-q"], cwd=root, env=_git_env(root), check=True, timeout=15)
        for step in report["rounds"]:
            name = step["witness"].encode()
            for text, expected in [(report["rulesA"], step["original"]), (step["candidate"], not step["original"])]:
                Path(root, ".gitignore").write_bytes(text.encode())
                result = git_ignored(root, [name], report["ignorecase"])
                if result is None or (name in result) != expected:
                    raise Error("Git could not confirm the counterexample.")
        for key, column in [("rulesA", "before"), ("rulesB", "after")]:
            Path(root, ".gitignore").write_bytes(report[key].encode())
            truth = git_ignored(root, names, report["ignorecase"])
            if truth is None:
                raise Error("Git did not complete the comparison.")
            for name, row in zip(names, rows, strict=True):
                if (name in truth) is not row[column]:
                    raise Error(f"Git disagrees on {column} for {name!r}")
    return subprocess.check_output(["git", "--version"], text=True, timeout=10).strip()


def replay(path):
    try:
        if path.stat().st_size > 2_000_000:
            raise Error("Report exceeds the 2 MB limit.")
        data = json.loads(path.read_text(encoding="utf-8"))
        version = verify(data)
        return f"{version} agreed on {len(data['checks'])} paths under both rule sets."
    except (OSError, KeyError, ValueError, AttributeError, TypeError, RecursionError, subprocess.SubprocessError) as exc:
        raise Error(f"Cannot replay report: {exc}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    try:
        print(replay(parser.parse_args().report))
    except Error as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
