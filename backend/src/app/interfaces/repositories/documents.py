"""Protocols of the document aggregate repositories."""

from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import Any, Protocol
from uuid import UUID

from pydantic import JsonValue

from src.app.contracts.documents.document_record import DocumentRecord
from src.app.contracts.documents.image_draft import ImageDraft
from src.app.contracts.documents.image_record import ImageRecord
from src.app.contracts.documents.material_details import MaterialDetails
from src.app.contracts.documents.material_record import MaterialRecord
from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.part_owner import PartOwner
from src.app.contracts.documents.part_record import PartRecord
from src.app.contracts.documents.shared_user_info import SharedUserInfo
from src.app.contracts.documents.statuses import (
    DocumentErrorCode,
    DocumentStatus,
    MaterialRole,
    PartStatus,
    SourceType,
)


class DocumentRepositoryProtocol(Protocol):
    """Public API of the documents table access."""

    async def get(self, document_id: UUID) -> DocumentRecord | None: ...

    async def begin_parsing(self, document_id: UUID) -> DocumentRecord | None: ...

    async def get_owned(self, document_id: UUID, owner_id: UUID) -> DocumentRecord | None: ...

    async def create(
        self,
        *,
        id: UUID | None = None,
        owner_id: UUID,
        title: str,
        source_type: SourceType,
        object_key: str,
        mime_type: str,
        size_bytes: int,
        checksum: str,
        source_uri: str | None = None,
        page_count: int | None = None,
    ) -> DocumentRecord: ...

    async def set_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        *,
        error_code: DocumentErrorCode | None = None,
        error_detail: str | None = None,
    ) -> DocumentRecord | None: ...

    async def set_topic_tree(
        self,
        document_id: UUID,
        topic_tree: Sequence[Mapping[str, Any]],
    ) -> DocumentRecord | None: ...

    async def count_active(self, owner_id: UUID, *, exclude: UUID | None = None) -> int: ...

    async def lock(self, document_id: UUID) -> DocumentRecord | None: ...

    async def refresh_status(
        self, document_id: UUID, *, generation_start_index: int | None = None
    ) -> DocumentRecord | None:
        """Return the document only when the selected generation transitions to terminal."""
        ...

    async def set_generation_start(self, document_id: UUID, index: int) -> None: ...

    async def lock_stale_uploaded(self, *, older_than: timedelta, limit: int) -> list[DocumentRecord]: ...

    async def stale_parsing(self, *, older_than: timedelta, limit: int) -> list[DocumentRecord]: ...

    async def fail_stale_parsing(self, document_id: UUID, *, older_than: timedelta) -> bool: ...

    async def touch(self, document_id: UUID) -> None: ...

    async def update_source(
        self,
        document_id: UUID,
        *,
        object_key: str,
        title: str | None = None,
        page_count: int | None = None,
        mime_type: str | None = None,
        size_bytes: int | None = None,
    ) -> None: ...


class DocumentPartRepositoryProtocol(Protocol):
    """Public API of the document_parts table access."""

    async def get(self, part_id: UUID) -> PartRecord | None: ...

    async def lock(self, part_id: UUID) -> PartRecord | None: ...

    async def part_owner(self, part_id: UUID) -> PartOwner | None: ...

    async def lock_stale(
        self, *, statuses: frozenset[PartStatus], older_than: timedelta, limit: int
    ) -> list[PartRecord]: ...

    async def touch(self, part_id: UUID) -> None: ...

    async def claim_stale_pending_widgets(self, *, older_than: timedelta, limit: int) -> list[UUID]:
        """Advance the recovery timestamp for stale published parts with pending widget usages."""
        ...

    async def mark_pending_widget_activity(self, part_id: UUID) -> bool:
        """Record that widget finishing started on a published part."""
        ...

    async def list_by_document(self, document_id: UUID) -> list[PartRecord]: ...

    async def count_refunded(self, part_ids: Sequence[UUID]) -> int: ...

    async def has_published_since(self, document_id: UUID, start_index: int) -> bool:
        """Whether any part with ``index >= start_index`` is published.

        A narrow ``SELECT EXISTS`` for the SSE handshake: it must not load
        ``source_markdown`` or the generated ``content`` of every part.
        """
        ...

    async def add_many(self, document_id: UUID, parts: Sequence[PartDraft]) -> list[PartRecord]: ...

    async def transition(
        self,
        part_id: UUID,
        expected: frozenset[PartStatus],
        to: PartStatus,
        *,
        error: str | None = None,
        bump_attempts: bool = False,
        content: dict[str, JsonValue] | None = None,
    ) -> bool: ...

    async def update_content(self, part_id: UUID, content: dict[str, JsonValue]) -> bool:
        """Replace the stored content of a part without touching its status.

        Story 2.7.4 rewrites one finished widget slot of an already published
        part, so the status and the watchdog anchor must stay untouched.
        """
        ...


class ImageRepositoryProtocol(Protocol):
    """Public API of the images table access."""

    async def get(self, image_id: UUID) -> ImageRecord | None: ...

    async def get_many(self, image_ids: Sequence[UUID]) -> list[ImageRecord]: ...

    async def list_by_document(self, document_id: UUID) -> list[ImageRecord]: ...

    async def add_many(self, document_id: UUID, images: Sequence[ImageDraft]) -> list[ImageRecord]: ...

    async def delete_by_document(self, document_id: UUID) -> list[ImageRecord]: ...

    async def update_descriptions(self, document_id: UUID, descriptions: Mapping[str, str | None]) -> None: ...


class UserMaterialRepositoryProtocol(Protocol):
    """Public API of the user_materials table access."""

    async def get_role(self, user_id: UUID, document_id: UUID) -> MaterialRole | None: ...

    async def create(
        self,
        *,
        user_id: UUID,
        document_id: UUID,
        role: MaterialRole,
        shared_by: UUID | None = None,
    ) -> MaterialRecord: ...

    async def list_by_user(self, user_id: UUID) -> list[MaterialRecord]: ...

    async def share_if_absent(self, user_id: UUID, document_id: UUID, shared_by: UUID) -> None: ...

    async def list_details(self, user_id: UUID, role: MaterialRole) -> list[MaterialDetails]: ...

    async def list_shared_with(self, document_id: UUID) -> list[SharedUserInfo]:
        """Users with the shared role on the document, oldest share first."""
        ...
