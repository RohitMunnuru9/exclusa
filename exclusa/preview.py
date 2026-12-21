"""Preview edits to a root .gitignore against a list of hypothetical paths."""

from ._engine import Error, Exclusa
from ._patterns import parse


class _VirtualTree(Exclusa):
    """One in-memory ignore file. Never probe the host for hypothetical files."""

    def __init__(self, rules, ignorecase):
        super().__init__(ignorecase=ignorecase, info_exclude=False)
        self._dir_lists[b""] = parse(rules.encode("utf-8"), source=".gitignore")

    def _parent_exists(self, full, d):
        return False

    def _all_candidates(self, lists, parts, depth):
        return self._dir_list(b"")

    def _is_dir_on_disk(self, rel):
        return False


def preview(rules: str, paths: list[str], *, ignorecase=False):
    """Return a decision for each relative path. A trailing slash denotes a folder."""
    engine = _VirtualTree(rules, ignorecase)
    results = []
    for path in paths:
        if path.startswith("/") or "\\" in path or ".." in path.split("/"):
            raise Error("Use relative paths with forward slashes and no '..' components.")
        decision = engine.decide(path, is_dir=path.endswith("/"))
        rule = decision.rule
        results.append({
            "path": path,
            "ignored": decision.ignored,
            "line": rule.lineno if rule else None,
            "rule": rule.line.decode("utf-8") if rule else None,
            "parent": decision.via_parent,
            "blocked": [p.lineno for p in decision.shadowed],
        })
    return results
