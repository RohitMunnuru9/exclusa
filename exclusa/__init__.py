"""exclusa: which files does .gitignore exclude? The exact answer git gives, proven against git.

    >>> import exclusa
    >>> ex = exclusa.Exclusa("path/to/repo")
    >>> ex.is_ignored("config/.env.example")
    >>> print(exclusa.explain(ex, "config/.env.example"))
"""

from ._engine import Decision, Error, Exclusa
from ._patterns import Pattern, parse
from ._wildmatch import wildmatch

__all__ = ["Decision", "Error", "Exclusa", "Pattern", "parse", "wildmatch", "is_ignored"]
__version__ = "0.1.0"


def is_ignored(path, root=".", **options) -> bool:
    """One-shot check: is ``path`` ignored in the working tree at ``root``?"""
    return Exclusa(root, **options).is_ignored(path)
