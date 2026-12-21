"""Deciding whether a path is ignored, in the same order git decides it (dir.c: prep_exclude,
last_matching_pattern_from_lists).

For ``a/b/c.txt`` git walks down the leading directories:

1. Read the root ``.gitignore``.
2. Check the directory ``a`` against every rule loaded so far. If the last rule that matches is a
   normal (not ``!``) rule, ``a`` is excluded, and so is everything inside it: the deeper
   ``.gitignore`` files are never read and no ``!`` rule can bring a file back. This is the
   "parent directory" rule that surprises people.
3. Otherwise read ``a/.gitignore`` and do the same for ``a/b``.
4. Finally check ``a/b/c.txt`` itself.

At each check the rule lists are searched in this order, and the first match wins:
the deepest ``.gitignore`` first and the root last, then ``.git/info/exclude``, then
``core.excludesFile``. Within one file the last matching line wins.
"""

from __future__ import annotations

import os
import stat
import sys
from dataclasses import dataclass, field

from ._patterns import Pattern, heavy_segments, matches, prefix_matches, read_pattern_file


class Error(Exception):
    """Every problem exclusa reports (bad paths, unreadable roots) is an exclusa.Error."""


@dataclass(frozen=True)
class Decision:
    """Why a path is or is not ignored."""

    path: str
    ignored: bool
    rule: Pattern | None  # the deciding rule, or None when no rule matched
    via_parent: str | None = None  # set when an excluded parent directory decided it
    shadowed: tuple[Pattern, ...] = ()  # "!" rules that matched but cannot apply (excluded parent)
    warnings: tuple[str, ...] = field(default=())


def _show(b: bytes) -> str:
    """Bytes to text for display and results. File names are bytes and may not be valid UTF-8
    (possible on Linux, and as a query anywhere); never let that raise."""
    try:
        return os.fsdecode(b)
    except UnicodeDecodeError:
        return b.decode("utf-8", "backslashreplace")


def _disk_path(root: bytes, rel: bytes, *more: bytes) -> bytes | None:
    """root/rel/more as a file-system path, or None when the name cannot exist on this file
    system (on Windows, bytes that are not valid UTF-8 cannot be turned into a file name)."""
    try:
        return os.path.join(root, *rel.split(b"/"), *more) if rel else os.path.join(root, *more)
    except (UnicodeError, ValueError):
        return None


def _linked(path: bytes) -> bool:
    """Do not descend into symlinks or Windows junctions."""
    try:
        info = os.lstat(path)
    except (OSError, UnicodeError, ValueError):
        return False
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", None) == 0xA0000003


def _to_bytes(path) -> bytes:
    if isinstance(path, bytes):
        return path
    if isinstance(path, str):
        return os.fsencode(path)
    if isinstance(path, os.PathLike):
        return os.fsencode(os.fspath(path))
    raise TypeError(f"path must be str, bytes or os.PathLike, not {type(path).__name__}")


class Exclusa:
    """Answers "is this path ignored?" for one working tree, exactly as git does.

    ``root`` is the top of the working tree (the folder that holds ``.git``).
    ``ignorecase`` mirrors git's ``core.ignorecase``. Git sets it to true on Windows and macOS when
    the repository is created, so pass the value your repository has; the default is the
    platform's usual value.
    ``excludes_file`` mirrors ``core.excludesFile``.
    """

    def __init__(self, root=".", *, ignorecase: bool | None = None, excludes_file=None, info_exclude: bool = True) -> None:
        root_b = _to_bytes(root)
        try:
            st = os.stat(root_b)
        except OSError as exc:
            raise Error(f"cannot open the root folder {_show(root_b)!r}: {exc.strerror}") from None
        if not stat.S_ISDIR(st.st_mode):
            raise Error(f"the root {_show(root_b)!r} is not a folder")
        self.root = os.path.abspath(root_b)
        self.ignorecase = (sys.platform in ("win32", "darwin")) if ignorecase is None else bool(ignorecase)
        self.warnings: list[str] = []
        self._dir_lists: dict[bytes, list[Pattern]] = {}
        self._prefix_cache: dict[tuple[int, bytes], set[int]] = {}
        self._global: list[Pattern] = []  # info/exclude first, then excludesFile: searched in this order
        if info_exclude:
            info = os.path.join(self.root, b".git", b"info", b"exclude")
            pats, warn = read_pattern_file(info, source=".git/info/exclude", base=b"", follow_symlinks=True)
            self._note(warn)
            self._global.append(pats)
        if excludes_file is not None:
            ef = _to_bytes(excludes_file)
            pats, warn = read_pattern_file(ef, source=_show(ef), base=b"", follow_symlinks=True)
            self._note(warn)
            self._global.append(pats)

    # ------------------------------------------------------------------ helpers

    def _note(self, warning: str | None) -> None:
        if warning and warning not in self.warnings:
            self.warnings.append(warning)

    def _parent_exists(self, full, d):
        if d in self._dir_lists:
            return True
        if _linked(full):
            raise Error(f"cannot query through linked directory {_show(d)!r}")
        return os.path.isdir(full)

    def _dir_list(self, d: bytes) -> list[Pattern]:
        """Patterns of the .gitignore in directory ``d`` (relative, b"" for the root)."""
        pats = self._dir_lists.get(d)
        if pats is None:
            rel = d + b"/.gitignore" if d else b".gitignore"
            pats, warn = [], None
            full = _disk_path(self.root, rel)
            if full is not None:  # None: a name this file system cannot hold, so no file is there
                base = d + b"/" if d else b""
                pats, warn = read_pattern_file(full, source=_show(rel), base=base, follow_symlinks=False)
            self._note(warn)
            self._dir_lists[d] = pats
        return pats

    def _last_match(self, lists: list[list[Pattern]], path: bytes, is_dir: bool, full: bytes | None = None) -> Pattern | None:
        """The rule that decides ``path``. ``full`` is the whole path being decided when ``path``
        is one of its parent folders; heavy patterns then match all parents in one pass."""
        for pats in lists:
            for pat in reversed(pats):
                # Basename rules cannot span folders. Avoid building a cache key per
                # rule on large files containing only names and extensions.
                if full is not None and not pat.no_dir and not (pat.dir_only and not is_dir):
                    segs = heavy_segments(pat)
                    if segs is not None:
                        key = (id(pat), full)
                        ks = self._prefix_cache.get(key)
                        if ks is None:
                            if len(self._prefix_cache) > 4096:
                                self._prefix_cache.clear()
                            ks = prefix_matches(pat, segs, full, self.ignorecase)
                            self._prefix_cache[key] = ks
                        if path.count(b"/") + 1 in ks:
                            return pat
                        continue
                if matches(pat, path, is_dir, self.ignorecase):
                    return pat
        return None

    def normalize(self, path) -> tuple[bytes, bool]:
        """Turn a user path into a clean "/"-separated path relative to the root.

        Returns (path, ends_with_slash). Raises exclusa.Error for paths outside the root.
        """
        raw = _to_bytes(path)
        if b"\0" in raw:
            raise Error("a path cannot contain a NUL byte")
        if os.sep == "\\":
            raw = raw.replace(b"\\", b"/")
        trailing = raw.endswith(b"/")
        if os.path.isabs(raw):
            try:
                rel = os.path.relpath(raw, self.root)
            except (UnicodeError, ValueError):
                raise Error(f"the absolute path {_show(raw)!r} cannot be used on this file system") from None
            raw = rel.replace(b"\\", b"/") if os.sep == "\\" else rel
        parts: list[bytes] = []
        for part in raw.split(b"/"):
            if part in (b"", b"."):
                continue
            if part == b"..":
                if not parts:
                    raise Error(f"{_show(_to_bytes(path))!r} is outside the root folder")
                parts.pop()
                continue
            if os.name == "nt" and (b":" in part or part.rstrip(b" ") in (b".", b"..")):
                raise Error("invalid Windows path component")
            parts.append(part)
        if not parts:
            raise Error("the path is empty or is the root folder itself")
        return b"/".join(parts), trailing

    def _is_dir_on_disk(self, rel: bytes) -> bool:
        try:
            full = _disk_path(self.root, rel)
            if full is None:
                return False
            st = os.lstat(full)
        except (OSError, UnicodeError, ValueError):  # missing, or a name this file system cannot hold
            return False
        return stat.S_ISDIR(st.st_mode)

    # ------------------------------------------------------------------ API

    def decide(self, path, *, is_dir: bool | None = None) -> Decision:
        """Full decision for one path: whether it is ignored, and the rule that decided it."""
        rel, trailing = self.normalize(path)
        shown = _show(rel)
        parts = rel.split(b"/")
        root_list = self._dir_list(b"")
        lists: list[list[Pattern]] = [root_list] if root_list else []
        d = b""
        full = self.root
        exists = True  # once a folder is missing on disk, no deeper .gitignore can exist
        for depth in range(1, len(parts)):
            d = d + b"/" + parts[depth - 1] if d else parts[0]
            if exists:
                try:
                    full = os.path.join(full, parts[depth - 1])
                    exists = self._parent_exists(full, d)
                except (UnicodeError, ValueError):
                    exists = False
            pat = self._last_match(lists + self._global, d, True, rel)
            if pat is not None and not pat.negative:
                if is_dir is None:
                    is_dir = trailing or self._is_dir_on_disk(rel)
                shadowed = tuple(
                    p for p in self._all_candidates(lists, parts, depth)
                    if p.negative and matches(p, rel, is_dir, self.ignorecase)
                )
                return Decision(shown, True, pat, via_parent=_show(d), shadowed=shadowed, warnings=tuple(self.warnings))
            sub = self._dir_list(d) if exists else None
            if sub:  # empty lists change nothing; skipping them keeps very deep paths fast
                lists.insert(0, sub)
        if is_dir is None:
            is_dir = trailing or self._is_dir_on_disk(rel)
        pat = self._last_match(lists + self._global, rel, is_dir, rel)
        return Decision(shown, pat is not None and not pat.negative, pat, warnings=tuple(self.warnings))

    def _all_candidates(self, lists, parts, depth):
        """Rules that would apply below an excluded directory, for explaining dead "!" rules."""
        out = [p for pats in lists + self._global for p in pats]
        # .gitignore files inside the excluded directory are never read by git, but a reader
        # may have put a "!" rule there; look at them too so explain() can mention them.
        # Stop at the first absent parent, even on a 10,000-component query.
        for k in range(depth, len(parts)):
            d = b"/".join(parts[:k])
            folder = _disk_path(self.root, d)
            if folder is None or _linked(folder) or not self._is_dir_on_disk(d):
                break
            out.extend(self._dir_list(d))
        return out

    def is_ignored(self, path, *, is_dir: bool | None = None) -> bool:
        """True when git would ignore ``path``. ``is_dir`` defaults to what is on disk."""
        return self.decide(path, is_dir=is_dir).ignored

    def walk(self, top=b""):
        """Yield every file under ``top`` that git would not ignore, as "/"-separated str paths.

        Like git it never enters an ignored directory, never follows symbolic links and skips ``.git``.
        """
        start, _ = self.normalize(top) if _to_bytes(top) not in (b"", b".") else (b"", False)
        yield from self._walk(start)

    def _walk(self, start: bytes):
        lists_stack: list[list[Pattern]] = []
        if start:
            folder = self.root
            for part in start.split(b"/"):
                folder = os.path.join(folder, part)
                if os.path.normcase(part).rstrip(b" .") == b".git" or _linked(folder):
                    raise Error("cannot walk Git metadata or linked directories")
            d = self.decide(start, is_dir=True)
            if d.ignored:
                return
            parts = start.split(b"/")
            lists_stack = [self._dir_list(b"/".join(parts[:k])) for k in range(len(parts), -1, -1)]
        else:
            lists_stack = [self._dir_list(b"")]
        stack = [(start, lists_stack)]
        while stack:
            d, lists = stack.pop()
            full = _disk_path(self.root, d) if d else self.root
            if full is None:
                continue
            try:
                entries = sorted(os.scandir(full), key=lambda e: e.name)
            except OSError as exc:
                self._note(f"cannot list {_show(d) or '.'}: {exc.strerror}")
                continue
            subdirs = []
            for e in entries:
                name = e.name
                if os.path.normcase(name) == b".git":
                    continue
                rel = d + b"/" + name if d else name
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                except OSError:
                    is_dir = False
                pat = self._last_match(lists + self._global, rel, is_dir)
                if pat is not None and not pat.negative:
                    continue
                if is_dir:
                    if os.name == "nt" and _linked(e.path):
                        continue
                    subdirs.append((rel, [self._dir_list(rel)] + lists))
                else:
                    yield _show(rel)
            stack.extend(reversed(subdirs))
