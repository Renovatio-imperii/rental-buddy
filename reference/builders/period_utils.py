"""Helpers for comparing URA MMYY period strings in SQLite.

URA stores contract and lease months as MMYY. Plain MIN/MAX string ordering
breaks across year boundaries (for example, ``1225`` sorts after ``0826``),
so every query that needs chronology must compare a numeric YYMM rank.
"""


def sqlite_mmyy_rank(column: str) -> str:
    """Return a validated SQLite expression that ranks MMYY as YYMM."""

    month = f"CAST(SUBSTR({column}, 1, 2) AS INTEGER)"
    year = f"CAST(SUBSTR({column}, 3, 2) AS INTEGER)"
    return (
        "CASE "
        f"WHEN LENGTH({column}) = 4 "
        f"AND {column} GLOB '[0-9][0-9][0-9][0-9]' "
        f"AND {month} BETWEEN 1 AND 12 "
        f"THEN ({year} * 100 + {month}) "
        "END"
    )


def sqlite_mmyy_extreme(column: str, aggregate: str) -> str:
    """Return the earliest/latest valid MMYY value using MIN or MAX."""

    aggregate = aggregate.upper()
    if aggregate not in {"MIN", "MAX"}:
        raise ValueError("aggregate must be MIN or MAX")
    ranked = f"{aggregate}({sqlite_mmyy_rank(column)})"
    return (
        f"CASE WHEN {ranked} IS NULL THEN NULL "
        f"ELSE printf('%02d%02d', ({ranked}) % 100, ({ranked}) / 100) END"
    )
