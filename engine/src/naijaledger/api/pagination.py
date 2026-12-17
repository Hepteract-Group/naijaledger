"""Shared pagination query params for /v1 list endpoints."""

from typing import Annotated, TypeVar

from fastapi import Query

from naijaledger.api.schemas import Page

LimitQuery = Annotated[int, Query(ge=1, le=200, description="Page size (max 200)")]
OffsetQuery = Annotated[int, Query(ge=0, description="Rows to skip")]

DEFAULT_LIMIT = 50

T = TypeVar("T")


def page_response(
    items: list[T],
    *,
    limit: int,
    offset: int,
    total: int,
) -> Page[T]:
    """Build a list Page: count is page length; total is the filtered archive size."""
    return Page(items=items, limit=limit, offset=offset, count=len(items), total=total)
