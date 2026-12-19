"""Small helpers to build throw-away working trees for tests."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from exclusa import Exclusa


class TreeCase(unittest.TestCase):
    """A test case with a fresh empty folder in ``self.root`` (bytes)."""

    def setUp(self) -> None:
        self._tmp = tempfile.mkdtemp(prefix="exclusa-test-")
        self.root = os.fsencode(self._tmp)

    def tearDown(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    def write(self, rel, data: bytes = b"") -> None:
        rel = os.fsencode(rel) if isinstance(rel, str) else rel
        full = os.path.join(self.root, *rel.split(b"/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data)

    def mkdir(self, rel) -> None:
        rel = os.fsencode(rel) if isinstance(rel, str) else rel
        os.makedirs(os.path.join(self.root, *rel.split(b"/")), exist_ok=True)

    def ex(self, gitignore: bytes | None = None, **kw) -> Exclusa:
        if gitignore is not None:
            self.write(".gitignore", gitignore)
        kw.setdefault("ignorecase", False)
        kw.setdefault("info_exclude", True)
        return Exclusa(self.root, **kw)

    def check(self, gitignore: bytes, cases: dict, **kw) -> None:
        """``cases`` maps "path" (file) or "path/" (folder) to the expected verdict."""
        for p in cases:
            if p.endswith("/"):
                self.mkdir(p.rstrip("/"))
            else:
                self.write(p)
        ex = self.ex(gitignore, **kw)
        for p, want in cases.items():
            with self.subTest(gitignore=gitignore, path=p):
                self.assertEqual(ex.is_ignored(p.rstrip("/")), want)
