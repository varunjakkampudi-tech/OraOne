"""Free-text search helpers shared by list endpoints.

List endpoints accept ``q`` and match it with ``ILIKE``. The user's text must
be treated literally: without escaping, ``q=%`` matches every row and
``q=_`` matches any single character, so search results (and any count
derived from them) lie. Pair the pattern with ``escape="\\\\"`` on the
``ilike`` call.
"""

from __future__ import annotations


def like_pattern(query: str) -> str:
    """Wrap ``query`` as a contains-pattern with LIKE wildcards escaped."""
    escaped = (
        query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    return f"%{escaped}%"


def ilike(column, query: str):
    """Case-insensitive literal-contains match for ``column``."""
    return column.ilike(like_pattern(query), escape="\\")
