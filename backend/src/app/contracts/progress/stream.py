"""Shared progress stream naming."""

from uuid import UUID


def stream_key(document_id: UUID, generation_index: int | None = None) -> str:
    key = f"progress:{document_id}"
    return key if generation_index is None else f"{key}:{generation_index}"
