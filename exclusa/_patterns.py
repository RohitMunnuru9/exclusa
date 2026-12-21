"""Reading gitignore files into patterns, following git's dir.c line by line.

Git's rules for one line (add_patterns_from_buffer, trim_trailing_spaces, parse_path_pattern):

* A UTF-8 byte-order mark is skipped only at the very start of the file.
* Lines end at LF only. One CR right before the LF is dropped; a lone CR is ordinary data,
  so a file with CR-only line endings is a single line.
* An empty line, and a line whose first byte is ``#``, is skipped. An indented ``#`` is a pattern.
* A NUL byte ends the line (git works on C strings).
* Trailing spaces are removed unless escaped with a backslash. Tabs are kept.
* ``!`` at the start negates; ``/`` at the end means "directories only" and is removed.
* A pattern with no ``/`` left in it matches the base name at any depth; otherwise it is
  matched against the whole path relative to the directory of its gitignore file.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass

from ._wildmatch import wildmatch

#: git ignores pattern files of this size or larger (dir.c: PATTERN_MAX_FILE_SIZE).
MAX_FILE_SIZE = 100 * 1024 * 1024

_BOM = b"\xef\xbb\xbf"


@dataclass(frozen=True)
class Pattern:
    """One gitignore rule, with where it came from."""

    pattern: bytes  # after removing "!" and the trailing "/"
    line: bytes  # the line as written (CR removed)
    source: str  # the file it came from, as given
    lineno: int
    base: bytes  # directory of the gitignore file, relative to the root, ending in "/" (or b"")
    negative: bool
    dir_only: bool
    no_dir: bool  # no "/" in the pattern: match the base name at any depth
    ends_with: bool  # "*literal": a fast suffix test
    literal_len: int  # length of the leading part with no glob characters

    def describe(self) -> str:
        return f"{self.source}:{self.lineno}:{self.line.decode('utf-8', 'backslashreplace')}"


# A single fixed byte class scans long literal prefixes in C. User rules
# are never compiled into regexes, and matching still uses wildmatch.
_SPECIAL = re.compile(rb"[*?\[\\]")


def simple_length(p: bytes) -> int:
    """Length of the leading part of ``p`` that holds no glob-special byte."""
    first = _SPECIAL.search(p)
    return first.start() if first else len(p)


def trim_trailing_spaces(line: bytes) -> bytes:
    """git's trim_trailing_spaces(): drop unescaped trailing spaces (only ' ', never tabs)."""
    if not line.endswith(b" "):
        return line
    last_space = -1
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if c == 32:
            if last_space < 0:
                last_space = i
        elif c == 92:  # backslash: the next byte is escaped
            i += 1
            if i >= n:
                return line
            last_space = -1
        else:
            last_space = -1
        i += 1
    return line[:last_space] if last_space >= 0 else line


def make_pattern(text: bytes, *, line: bytes, source: str, lineno: int, base: bytes) -> Pattern:
    negative = text.startswith(b"!")
    if negative:
        text = text[1:]
    dir_only = text.endswith(b"/")
    if dir_only:
        text = text[:-1]
    literal_len = simple_length(text)
    return Pattern(
        pattern=text,
        line=line,
        source=source,
        lineno=lineno,
        base=base,
        negative=negative,
        dir_only=dir_only,
        no_dir=b"/" not in text,
        ends_with=len(text) > 0 and text[0] == 42 and simple_length(text[1:]) == len(text) - 1,
        literal_len=literal_len,
    )


def parse(data: bytes, *, source: str = "<string>", base: bytes = b"") -> list[Pattern]:
    """Parse the bytes of one gitignore file into patterns, exactly as git reads them."""
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError(f"gitignore content must be bytes, not {type(data).__name__}")
    data = bytes(data)
    if data.startswith(_BOM):
        data = data[3:]
    patterns = []
    for lineno, raw in enumerate(data.split(b"\n"), 1):
        if not raw or raw[0] == 35:  # empty, or a comment
            continue
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        nul = raw.find(b"\0")
        text = raw if nul < 0 else raw[:nul]
        text = trim_trailing_spaces(text)
        patterns.append(make_pattern(text, line=raw, source=source, lineno=lineno, base=base))
    return patterns


def read_pattern_file(path: str, *, source: str, base: bytes, follow_symlinks: bool) -> tuple[list[Pattern], str | None]:
    """Read a pattern file the way git does. Returns (patterns, warning or None).

    A missing file gives no patterns. Like git, a ``.gitignore`` that is a symbolic link is not
    followed, and a file of 100 MiB or more is skipped with a warning.
    """
    try:
        st = os.stat(path) if follow_symlinks else os.lstat(path)
    except (FileNotFoundError, NotADirectoryError, UnicodeError, ValueError):
        return [], None
    except OSError as exc:
        return [], f"cannot read {source}: {exc.strerror}"
    if stat.S_ISLNK(st.st_mode):
        return [], f"ignoring {source}: it is a symbolic link"
    if not stat.S_ISREG(st.st_mode):
        return [], f"ignoring {source}: not a regular file"
    if st.st_size >= MAX_FILE_SIZE:
        return [], f"ignoring {source}: {st.st_size} bytes is over git's 100 MiB limit"
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as exc:
        return [], f"cannot read {source}: {exc.strerror}"
    return parse(data, source=source, base=base), None


def _ncmp(a: bytes, b: bytes, casefold: bool) -> bool:
    """Byte-equality, with ASCII-only case folding when asked (git's fspathncmp)."""
    if not casefold:
        return a == b
    return a.lower() == b.lower()  # bytes.lower() folds ASCII only, like git


def match_basename(pat: Pattern, basename: bytes, casefold: bool) -> bool:
    p, plen = pat.pattern, len(pat.pattern)
    if pat.literal_len == plen:
        return plen == len(basename) and _ncmp(p, basename, casefold)
    if pat.ends_with:
        tail = p[1:]
        return len(tail) <= len(basename) and _ncmp(tail, basename[len(basename) - len(tail) :], casefold)
    # A mismatch before the first wildcard cannot be repaired by a later star.
    n = pat.literal_len
    if n and not _ncmp(p[:n], basename[:n], casefold):
        return False
    return wildmatch(p, basename, pathname=False, casefold=casefold)


def match_pathname(pat: Pattern, path: bytes, casefold: bool) -> bool:
    p = pat.pattern
    prefix = pat.literal_len
    if p.startswith(b"/"):
        p = p[1:]
        prefix -= 1
    base = pat.base[:-1] if pat.base else b""
    baselen = len(base)
    if len(path) < baselen + 1 or (baselen and path[baselen : baselen + 1] != b"/"):
        return False
    if not _ncmp(path[:baselen], base, casefold):
        return False
    name = path[baselen + 1 :] if baselen else path
    if prefix > 0:
        if prefix > len(name):
            return False
        if not _ncmp(p[:prefix], name[:prefix], casefold):
            return False
        lit = p[:prefix]
        p = p[prefix:]
        name = name[prefix:]
        if not p and not name:
            return True
        # The cut-off literal part decides whether a "**" at the start of the rest is special.
        return wildmatch(p, name, pathname=True, casefold=casefold, boundary=lit.endswith(b"/"))
    return wildmatch(p, name, pathname=True, casefold=casefold)


def _rest_after_literal(pat: Pattern) -> tuple[bytes, bytes]:
    """Split a pathname pattern the way match_pathname() does: (literal prefix, the rest)."""
    p = pat.pattern
    prefix = pat.literal_len
    if p.startswith(b"/"):
        p = p[1:]
        prefix -= 1
    return p[:prefix], p[prefix:]


def _is_doublestar_segment(seg: bytes) -> bool:
    return len(seg) >= 2 and seg.count(b"*") == len(seg)


_HEAVY_CACHE: dict[bytes, list[bytes] | None] = {}


def heavy_segments(pat: Pattern) -> list[bytes] | None:
    """The segments of the pattern's rest, when it is worth matching folder by folder.

    Patterns with several "**" segments are matched against every parent folder of a path; with
    the plain matcher that costs one full match per folder. For those patterns we instead walk the
    path once, segment by segment (see prefix_matches). Only "simple" patterns qualify: no
    backslash, no bracket, no empty segment; everything else keeps git's exact algorithm.
    """
    key = pat.pattern + b"\0" + bytes([pat.literal_len % 256]) + pat.base
    if key in _HEAVY_CACHE:
        return _HEAVY_CACHE[key]
    lit, rest = _rest_after_literal(pat)
    segs = rest.split(b"/")
    ok = (not pat.no_dir and rest and (not lit or lit.endswith(b"/")) and b"\\" not in rest and b"[" not in rest and all(segs)
          and sum(_is_doublestar_segment(s) for s in segs) >= 3)
    result = segs if ok else None
    if len(_HEAVY_CACHE) > 10000:
        _HEAVY_CACHE.clear()
    _HEAVY_CACHE[key] = result
    return result


def prefix_matches(pat: Pattern, segs: list[bytes], path: bytes, casefold: bool) -> set[int]:
    """For a heavy pattern: the k (number of path segments) whose prefix the pattern matches.

    Equivalent to running match_pathname() on each "a", "a/b", "a/b/c"... of ``path``:
    the literal prefix is compared the same way, and in the rest a "**" segment matches zero or
    more whole segments (one or more when it is the last segment, because the text then has to
    continue after the "/"), while any other segment matches exactly one text segment through
    git's own matcher. tests/test_selfcheck.py compares the two on hundreds of thousands of cases.
    """
    lit, _ = _rest_after_literal(pat)
    base = pat.base[:-1] if pat.base else b""
    parts = path.split(b"/")
    base_segs = base.count(b"/") + 1 if base else 0
    if base and not _ncmp(path[: len(base) + 1], base + b"/", casefold):
        return set()
    name = path[len(base) + 1 :] if base else path
    if len(name) < len(lit) or not _ncmp(name[: len(lit)], lit, casefold):
        return set()
    T = name[len(lit) :].split(b"/")
    n = len(T)
    m = len(segs)
    cache: dict[tuple[int, int], bool] = {}
    reach = [False] * (n + 1)
    reach[0] = True
    for i, seg in enumerate(segs):
        nxt = [False] * (n + 1)
        if _is_doublestar_segment(seg):
            last = i == m - 1
            first = next((j for j in range(n + 1) if reach[j]), None)
            if first is not None:
                for j in range(first + (1 if last else 0), n + 1):
                    nxt[j] = True
        else:
            for j in range(n):
                if reach[j]:
                    key = (i, j)
                    hit = cache.get(key)
                    if hit is None:
                        hit = wildmatch(seg, T[j], pathname=True, casefold=casefold)
                        cache[key] = hit
                    if hit:
                        nxt[j + 1] = True
        reach = nxt
    out = set()
    for k in range(base_segs + 1, len(parts) + 1):
        name_k = b"/".join(parts[base_segs:k])
        if len(name_k) < len(lit):
            continue
        j = name_k[len(lit) :].count(b"/") + 1
        if reach[j]:
            out.add(k)
    return out


def matches(pat: Pattern, path: bytes, is_dir: bool, casefold: bool) -> bool:
    """Does this one pattern apply to ``path`` (relative to the root, "/"-separated)?"""
    if pat.dir_only and not is_dir:
        return False
    if pat.no_dir:
        return match_basename(pat, path.rsplit(b"/", 1)[-1], casefold)
    return match_pathname(pat, path, casefold)
