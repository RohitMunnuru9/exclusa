"""The one-pass folder matcher used for heavy "**" patterns must agree with git's algorithm.

For random heavy patterns and random paths, prefix_matches() is compared with running the
git-faithful match_pathname() on every parent folder separately. Set EXCLUSA_SELFCHECK=N to run
N cases instead of the default.
"""

from __future__ import annotations

import os
import random
import unittest

from exclusa._patterns import heavy_segments, make_pattern, match_pathname, prefix_matches

SEGS = [b"**", b"**", b"***", b"a", b"b", b"*", b"a*", b"*b", b"?", b"a?b", b"**a", b"a**", b"ab", b"x*y", b"A"]
NAMES = [b"a", b"b", b"ab", b"aab", b"A", b"x", b"xy", b"axb", b"ba", b"", b"b*"]


def random_pattern(rng: random.Random) -> bytes:
    segs = [rng.choice(SEGS) for _ in range(rng.randint(3, 9))]
    for _ in range(3):
        segs.insert(rng.randrange(len(segs) + 1), b"**")
    p = b"/".join(segs)
    return (b"/" + p) if rng.random() < 0.3 else p


def random_path(rng: random.Random) -> bytes:
    parts = [rng.choice(NAMES) or b"a" for _ in range(rng.randint(1, 12))]
    return b"/".join(parts)


def compare(cases: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    bad = []
    done = 0
    while done < cases:
        text = random_pattern(rng)
        base = rng.choice([b"", b"a/", b"a/b/"])
        pat = make_pattern(text, line=text, source="t", lineno=1, base=base)
        segs = heavy_segments(pat)
        if segs is None:
            continue
        path = base + random_path(rng) if base and rng.random() < 0.8 else random_path(rng)
        fold = rng.random() < 0.3
        got = prefix_matches(pat, segs, path, fold)
        parts = path.split(b"/")
        for k in range(1, len(parts) + 1):
            want = match_pathname(pat, b"/".join(parts[:k]), fold)
            if want != (k in got):
                bad.append(f"pattern={text!r} base={base!r} path={path!r} k={k} fold={fold}: faithful={want}")
        done += 1
    return bad


class SelfCheck(unittest.TestCase):
    def test_one_pass_equals_faithful_on_every_parent_folder(self):
        n = int(os.environ.get("EXCLUSA_SELFCHECK", "3000"))
        bad = compare(n, 12345)
        self.assertEqual(bad, [], "\n".join(bad[:20]))


if __name__ == "__main__":
    unittest.main()
