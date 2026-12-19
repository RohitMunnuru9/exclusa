"""Glob matching with the exact semantics of git's wildmatch.c, without its exponential worst case.

Git matches each gitignore pattern with ``dowild()`` in wildmatch.c, a recursive backtracking matcher.
We follow that function step by step, including its quirks, because "exactly like git" is the whole
point: ``[z-a]`` matches ``z``, upper-case letters inside a bracket never match when case folding is
on, and an unknown ``[:class:]`` makes the pattern fail.

The one deliberate difference is speed. ``dowild()`` is a pure function of (pattern position, text
position), so we memoise it. Git re-explores the same pairs again and again on patterns such as
``a/**/b/**/b/**/b/c`` and can run for minutes; here each pair is solved once, so the work is bounded
by ``len(pattern) * len(text)`` states.

Everything works on bytes, as git does: ``?`` matches one byte, not one character.
"""

from __future__ import annotations

import sys

MATCH = 0
NOMATCH = 1
ABORT_ALL = -1
ABORT_TO_STARSTAR = -2

_STAR, _QMARK, _LBRACKET, _RBRACKET, _BACKSLASH = 42, 63, 91, 93, 92
_SLASH, _COLON, _DASH, _BANG, _CARET = 47, 58, 45, 33, 94
_GLOB_SPECIAL = frozenset(b"*?[\\")


def is_glob_special(c: int) -> bool:
    return c in _GLOB_SPECIAL


def _lower(c: int) -> int:
    return c + 32 if 65 <= c <= 90 else c


def _is_upper(c: int) -> bool:
    return 65 <= c <= 90


def _is_lower(c: int) -> bool:
    return 97 <= c <= 122


def _is_digit(c: int) -> bool:
    return 48 <= c <= 57


def _is_alpha(c: int) -> bool:
    return _is_upper(c) or _is_lower(c)


def _is_space(c: int) -> bool:
    # git's sane_ctype: space, \t, \n, \r only (no \v or \f).
    return c in (32, 9, 10, 13)


def _class_matches(name: bytes, c: int, casefold: bool) -> bool | None:
    """Return whether byte ``c`` is in POSIX class ``name``; None for an unknown class."""
    if name == b"alnum":
        return _is_alpha(c) or _is_digit(c)
    if name == b"alpha":
        return _is_alpha(c)
    if name == b"blank":
        return c in (32, 9)
    if name == b"cntrl":
        return c < 32 or c == 127
    if name == b"digit":
        return _is_digit(c)
    if name == b"graph":
        return 33 <= c <= 126
    if name == b"lower":
        return _is_lower(c)
    if name == b"print":
        return 32 <= c <= 126
    if name == b"punct":
        return 33 <= c <= 126 and not (_is_alpha(c) or _is_digit(c))
    if name == b"space":
        return _is_space(c)
    if name == b"upper":
        return _is_upper(c) or (casefold and _is_lower(c))
    if name == b"xdigit":
        return _is_digit(c) or 97 <= c <= 102 or 65 <= c <= 70
    return None


class _Wild:
    __slots__ = ("p", "t", "pathname", "fold", "memo")

    def __init__(self, pattern: bytes, text: bytes, pathname: bool, casefold: bool) -> None:
        self.p = pattern
        self.t = text
        self.pathname = pathname
        self.fold = casefold
        self.memo: dict[int, int] = {}

    def dowild(self, p: int, t: int) -> int:
        key = p * (len(self.t) + 1) + t
        result = self.memo.get(key)
        if result is None:
            result = self._dowild(p, t)
            self.memo[key] = result
        return result

    def _dowild(self, p: int, t: int) -> int:  # noqa: C901 - mirrors git's dowild() on purpose
        P, T = self.p, self.t
        plen, tlen = len(P), len(T)
        pathname, fold = self.pathname, self.fold
        pstart = p  # git's local "pattern": where this call started

        while p < plen:
            p_ch = P[p]
            t_ch = T[t] if t < tlen else 0
            if t_ch == 0 and p_ch != _STAR:
                return ABORT_ALL
            if fold:
                t_ch = _lower(t_ch)
                p_ch = _lower(p_ch)

            if p_ch == _BACKSLASH:
                # Literal match with the next pattern byte (not case-folded, as in git).
                p += 1
                p_ch = P[p] if p < plen else 0
                if t_ch != p_ch:
                    return NOMATCH
                t += 1
                p += 1
                continue

            if p_ch == _QMARK:
                if pathname and t_ch == _SLASH:
                    return NOMATCH
                t += 1
                p += 1
                continue

            if p_ch == _STAR:
                p += 1
                if p < plen and P[p] == _STAR:
                    prev_p = p - 2
                    while p < plen and P[p] == _STAR:
                        p += 1
                    nxt = P[p] if p < plen else 0
                    if (prev_p < pstart or P[prev_p] == _SLASH) and (
                        nxt == 0 or nxt == _SLASH or (nxt == _BACKSLASH and p + 1 < plen and P[p + 1] == _SLASH)
                    ):
                        # "**/" may match zero directories: try the rest right here first.
                        if nxt == _SLASH and self.dowild(p + 1, t) == MATCH:
                            return MATCH
                        match_slash = True
                    else:
                        match_slash = False
                else:
                    # Without pathname semantics a single '*' also crosses '/'.
                    match_slash = not pathname

                nxt = P[p] if p < plen else 0
                if nxt == 0:
                    # A trailing "**" matches everything; a trailing "*" stops at '/'.
                    if not match_slash and T.find(b"/", t) >= 0:
                        return NOMATCH
                    return MATCH
                if not match_slash and nxt == _SLASH:
                    # "*/" consumes exactly one directory name.
                    slash = T.find(b"/", t)
                    if slash < 0:
                        return NOMATCH
                    t = slash + 1
                    p += 1
                    continue

                while True:
                    if t_ch == 0:
                        break
                    if not is_glob_special(nxt):
                        # Skip ahead to the next occurrence of the literal that follows the star.
                        want = _lower(nxt) if fold else nxt
                        while True:
                            c = T[t] if t < tlen else 0
                            if c == 0 or (not match_slash and c == _SLASH):
                                t_ch = c
                                break
                            if fold:
                                c = _lower(c)
                            t_ch = c
                            if c == want:
                                break
                            t += 1
                        if t_ch != want:
                            return ABORT_ALL if match_slash else ABORT_TO_STARSTAR
                    matched = self.dowild(p, t)
                    if matched != NOMATCH:
                        if not match_slash or matched != ABORT_TO_STARSTAR:
                            return matched
                    elif not match_slash and t_ch == _SLASH:
                        return ABORT_TO_STARSTAR
                    t += 1
                    t_ch = T[t] if t < tlen else 0
                return ABORT_ALL

            if p_ch == _LBRACKET:
                p += 1
                p_ch = P[p] if p < plen else 0
                if p_ch == _CARET:
                    p_ch = _BANG
                negated = p_ch == _BANG
                if negated:
                    p += 1
                    p_ch = P[p] if p < plen else 0
                prev_ch = 0
                matched_class = False
                while True:
                    if p_ch == 0:
                        return ABORT_ALL
                    if p_ch == _BACKSLASH:
                        p += 1
                        p_ch = P[p] if p < plen else 0
                        if p_ch == 0:
                            return ABORT_ALL
                        if t_ch == p_ch:
                            matched_class = True
                    elif p_ch == _DASH and prev_ch and p + 1 < plen and P[p + 1] != _RBRACKET:
                        p += 1
                        p_ch = P[p]
                        if p_ch == _BACKSLASH:
                            p += 1
                            p_ch = P[p] if p < plen else 0
                            if p_ch == 0:
                                return ABORT_ALL
                        if prev_ch <= t_ch <= p_ch:
                            matched_class = True
                        elif fold and _is_lower(t_ch) and prev_ch <= t_ch - 32 <= p_ch:
                            matched_class = True
                        p_ch = 0  # so that prev_ch becomes 0: no range may chain from here
                    elif p_ch == _LBRACKET and p + 1 < plen and P[p + 1] == _COLON:
                        s = p + 2
                        p = s
                        while p < plen and P[p] != _RBRACKET:
                            p += 1
                        if p >= plen:
                            return ABORT_ALL
                        i = p - s - 1
                        if i < 0 or P[p - 1] != _COLON:
                            # No ":]": treat the '[' as an ordinary member of the set.
                            p = s - 2
                            p_ch = _LBRACKET
                            if t_ch == p_ch:
                                matched_class = True
                        else:
                            hit = _class_matches(P[s : s + i], t_ch, fold)
                            if hit is None:
                                return ABORT_ALL  # malformed [:class:]
                            if hit:
                                matched_class = True
                            p_ch = 0
                    elif t_ch == p_ch:
                        matched_class = True
                    prev_ch = p_ch
                    p += 1
                    p_ch = P[p] if p < plen else 0
                    if p_ch == _RBRACKET:
                        break
                if matched_class == negated or (pathname and t_ch == _SLASH):
                    return NOMATCH
                t += 1
                p += 1
                continue

            if t_ch != p_ch:
                return NOMATCH
            t += 1
            p += 1

        return NOMATCH if t < tlen else MATCH


def wildmatch(pattern: bytes, text: bytes, *, pathname: bool, casefold: bool = False) -> bool:
    """True when ``text`` matches ``pattern`` the way git's wildmatch() decides it."""
    stars = pattern.count(b"*")
    needed = 4 * stars + 200
    old = sys.getrecursionlimit()
    if needed > old:
        sys.setrecursionlimit(needed)
    try:
        return _Wild(pattern, text, pathname, casefold).dowild(0, 0) == MATCH
    finally:
        if needed > old:
            sys.setrecursionlimit(old)
