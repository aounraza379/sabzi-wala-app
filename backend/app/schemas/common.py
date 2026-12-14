"""Shared API response envelopes and pagination helpers (`06` §2.1)."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated envelope (`06` §2.1)."""

    items: list[T]
    total: int
    limit: int
    offset: int
    has_more: bool


def build_paginated_response(
    *,
    items: list[T],
    total: int,
    limit: int,
    offset: int,
) -> PaginatedResponse[T]:
    """Construct a standard paginated response."""
    return PaginatedResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )
