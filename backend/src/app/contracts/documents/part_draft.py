"""Typed input for inserting new document parts (replaces raw dicts)."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import JsonValue

from src.app.contracts.documents.part_plan import PartSourceRange


@dataclass(frozen=True, slots=True)
class PartDraft:
    """Data for a new document_parts row; the repository owns the defaults."""

    index: int
    title: str
    topic_ids: list[str]
    source_markdown: str
    token_count: int
    quota_period_start: date | None
    profile: dict[str, Any] | None = None
    content: dict[str, JsonValue] | None = None
    source_ranges: tuple[PartSourceRange, ...] = ()
