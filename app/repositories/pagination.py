"""Reusable SQLAlchemy pagination and search helpers."""

import math
from collections.abc import Callable
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.schemas.common import PaginatedResponse


def escape_like_term(term: str) -> str:
    """Escape LIKE wildcard characters so user search input behaves literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contains_ilike_pattern(term: str) -> str:
    """Build a safe case-insensitive substring pattern."""
    return f"%{escape_like_term(term.strip())}%"


def paginate_select[T](
    db: Session,
    stmt: Select[tuple[T]],
    *,
    page: int,
    page_size: int,
) -> tuple[list[T], int]:
    """Execute count + limit/offset pagination for an ordered SQLAlchemy Select."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.scalar(count_stmt) or 0)
    offset = (page - 1) * page_size
    items = list(db.scalars(stmt.offset(offset).limit(page_size)).all())
    return items, total


def build_paginated_response[ModelT, SchemaT](
    items: list[ModelT],
    *,
    total: int,
    page: int,
    page_size: int,
    mapper: Callable[[ModelT], SchemaT],
) -> PaginatedResponse[SchemaT]:
    """Build a standardized PaginatedResponse envelope."""
    total_pages = max(1, math.ceil(total / page_size)) if total else 0
    return PaginatedResponse[SchemaT](
        items=[mapper(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def resolve_sort_order(
    *,
    sort_by: str,
    sort_dir: str,
    allowed_columns: dict[str, Any],
    default_column: Any,
) -> Any:
    """Resolve a safe ORDER BY clause from an explicit column allowlist."""
    column = allowed_columns.get(sort_by, default_column)
    return column.desc() if sort_dir.lower() == "desc" else column.asc()
