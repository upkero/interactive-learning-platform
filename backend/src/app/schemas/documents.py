"""HTTP schemas of the documents area (stories 1.4.3-1.4.7).

They are the OpenAPI contract for the frontend client: statuses mirror
the DB-safe StrEnum values of ``contracts.documents.statuses``.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from src.app.contracts.documents import DocumentErrorCode


class DocumentCreatedOut(BaseModel):
    """Body of 201 after a successful upload or import."""

    id: UUID
    status: Literal["uploaded", "parsing", "parsed", "generating", "done", "failed"]


class DocumentImportRequest(BaseModel):
    """Body of ``POST /documents/import`` (story 1.4.4).

    The link shape is validated in the service (not by a Pydantic
    ``HttpUrl``) so a rejected URL answers the unified 422
    ``invalid_gdocs_url`` error format.
    """

    url: str = Field(min_length=1, max_length=2048)


class PartSummaryOut(BaseModel):
    id: UUID
    index: int
    title: str
    status: Literal["queued", "main_pass", "resolving", "assembling", "published", "failed"]
    stage_changed_at: datetime | None = None


class SharedWithOut(BaseModel):
    display_name: str | None
    email: str
    shared_at: datetime


class LatestGenerationOut(BaseModel):
    start_index: int
    outcome: Literal["generating", "succeeded", "partial", "failed"]
    refunded_credits: int


class DocumentOut(BaseModel):
    """Body of ``GET /documents/{id}``."""

    id: UUID
    title: str
    status: Literal["uploaded", "parsing", "parsed", "generating", "done", "failed"]
    # parse_failed, gdocs_not_public, … (story 1.9)
    error_code: DocumentErrorCode | None = None
    page_count: int | None
    role: Literal["owner", "shared"]
    source_url: str | None = Field(description="Presigned URL of the source file; for gdocs — the original link.")
    parts: list[PartSummaryOut]
    latest_generation: LatestGenerationOut | None = None
    shared_with: list[SharedWithOut] = Field(
        default_factory=list,
        description="Filled only for the owner; shared users see an empty list.",
    )


class TopicNodeOut(BaseModel):
    """Recursive node of ``GET /documents/{id}/topics`` (story 1.4.5)."""

    id: str
    title: str
    level: int
    tokens: int = Field(description="Token sum of the whole subtree.")
    children: list["TopicNodeOut"]


class TopicTreeOut(BaseModel):
    topics: list[TopicNodeOut]


class PlanRequest(BaseModel):
    """Body of ``POST /documents/{id}/plan`` (story 1.4.6)."""

    topic_ids: list[str] = Field(default_factory=list, max_length=500)


class PlannedPartOut(BaseModel):
    index: int
    title: str
    tokens: int


class PlanResponse(BaseModel):
    """Preview of the generation: parts, cost and the remaining quota.

    ``cost`` is the number of parts the generation would create;
    nothing is reserved by the plan call.
    """

    parts: list[PlannedPartOut]
    cost: int
    available: int


class GenerationAnswersIn(BaseModel):
    level: Literal["novice", "intermediate", "advanced"]
    goal: Literal["exam", "understand", "refresh"]
    depth: Literal["overview", "standard", "deep"]


class GenerateRequest(BaseModel):
    topic_ids: list[str] = Field(max_length=500)
    answers: GenerationAnswersIn


class GenerateResponse(BaseModel):
    document_id: UUID
    part_ids: list[UUID]
    cost: int
    available: int
