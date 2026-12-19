"""Warnings for gitignore files: lines that silently do nothing, or do something surprising.

Every warning describes a behaviour of git that the test suite proves, so a warning is never a
guess about style. Each finding is (line number or 0 for the whole file, code, message).
"""

from __future__ import annotations

from ._patterns import Pattern, matches, parse

_CLASSES = {b"alnum", b"alpha", b"blank", b"cntrl", b"digit", b"graph", b"lower", b"print", b"punct", b"space",
            b"upper", b"xdigit"}


def _bracket_problems(p: bytes) -> list[str]:
    """Unclosed brackets and unknown [:classes:] make git's matcher give up on the whole line."""
    out = []
    i = 0
    n = len(p)
    while i < n:
        c = p[i]
        if c == 92:
            i += 2
            continue
        if c == 91:
            j = i + 1
            if j < n and p[j] in b"!^":
                j += 1
            first = True
            closed = False
            while j < n:
                if p[j] == 92:
                    j += 2
                    first = False
                    continue
                if p[j] == 91 and j + 1 < n and p[j + 1] == 58:
                    k = p.find(b"]", j + 2)
                    if k > 0 and p[k - 1] == 58:
                        name = p[j + 2 : k - 1]
                        if name not in _CLASSES:
                            out.append(f"unknown class [:{name.decode('ascii', 'replace')}:]: this line can never match")
                        j = k + 1
                        first = False
                        continue
                if p[j] == 93 and not first:
                    closed = True
                    break
                first = False
                j += 1
            if not closed:
                out.append("unclosed '[': this line can never match")
                return out
            i = j + 1
            continue
        i += 1
    return out


def lint_bytes(data: bytes, *, ignorecase: bool = False) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or (len(data) > 1 and data.count(b"\0") > len(data) // 4):
        findings.append((0, "utf16", "the file looks like UTF-16 (PowerShell 5 '>' writes it): "
                                     "git ignores nothing from it. Save it as UTF-8."))
    if b"\r" in data and b"\n" not in data:
        findings.append((0, "cr-only", "lines end in CR only: git reads the whole file as one line."))
    pats = parse(data, source="<lint>")
    for raw_no, raw in enumerate(data.split(b"\n"), 1):
        stripped = raw.rstrip(b"\r")
        if stripped.endswith(b" ") and not stripped.endswith(b"\\ ") and stripped.strip(b" "):
            findings.append((raw_no, "trailing-space",
                             "trailing spaces are removed by git; escape the last one as '\\ ' if you mean it"))
        if stripped[:1] in (b" ", b"\t") and stripped.lstrip(b" \t").startswith(b"#"):
            findings.append((raw_no, "indented-comment", "an indented '#' line is a pattern, not a comment"))
        if stripped.endswith(b"\t"):
            findings.append((raw_no, "trailing-tab", "a trailing tab is kept as part of the pattern"))
    for i, pat in enumerate(pats):
        body = pat.pattern
        where = pat.lineno
        for msg in _bracket_problems(body):
            findings.append((where, "never-matches", msg))
        if body == b"" or b"//" in body or body.startswith((b"./", b"../")) or body in (b".", b".."):
            findings.append((where, "never-matches", "this pattern can never match a path ('//', './', '../' or empty)"))
        if ignorecase and b"[" in body:
            for seg in body.split(b"[")[1:]:
                inner = seg.split(b"]")[0]
                if any(65 <= c <= 90 for c in inner) and b"[:" not in b"[" + inner:
                    findings.append((where, "ignorecase-bracket",
                                     "with core.ignorecase=true git never matches upper-case letters inside [...]; "
                                     "write them in lower case"))
                    break
        if pat.negative:
            dead = _dead_negation(pats, pat, ignorecase)  # the whole file: a later '!folder/' can revive it
            if dead is not None:
                folder, rule = dead
                findings.append((where, "dead-negation",
                                 f"'!' cannot re-include anything here: its folder '{folder}' is already excluded "
                                 f"by line {rule.lineno} ('{rule.line.decode('utf-8', 'replace')}')"))
    return sorted(findings, key=lambda f: f[0])


def _dead_negation(before: list[Pattern], neg: Pattern, ignorecase: bool):
    """If the literal folders leading to a "!" rule are excluded by earlier rules, report one."""
    body = neg.pattern.lstrip(b"/")
    if b"/" not in body:
        return None
    lead = body.rsplit(b"/", 1)[0]
    parts = []
    for part in lead.split(b"/"):
        if any(c in part for c in b"*?[\\"):
            break
        parts.append(part)
    for k in range(1, len(parts) + 1):
        folder = b"/".join(parts[:k])
        last = None
        for pat in before:
            if matches(pat, folder, True, ignorecase):
                last = pat
        if last is not None and not last.negative:
            return folder.decode("utf-8", "replace"), last
    return None
