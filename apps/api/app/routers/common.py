from __future__ import annotations

from dataclasses import dataclass

from fastapi import Query


@dataclass
class Pg:
    page: int
    size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.size


def pg(page: int = Query(1, ge=1, le=100000), page_size: int = Query(25, ge=1, le=200)) -> Pg:
    return Pg(page, page_size)


def like(q: str) -> str:
    """Escape LIKE wildcards in user input (use with .ilike(pattern, escape='\\\\'))."""
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
