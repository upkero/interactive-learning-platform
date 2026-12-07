"""A progress event built inside a transaction and published after commit."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import NotRequired, TypedDict
from uuid import UUID

from src.app.contracts.documents.statuses import DocumentErrorCode
from src.app.contracts.progress.event_type import ProgressEventType

type MessageParams = dict[str, str | int]


class ProgressPayload(TypedDict):
    """Stored events carry a translation key or a previously rendered message."""

    type: str
    ts: str
    message_key: NotRequired[str]
    message: NotRequired[str]
    message_params: NotRequired[MessageParams]
    part_id: NotRequired[str]
    stage: NotRequired[str]
    error_code: NotRequired[str]
    key_terms: NotRequired[list[str]]


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    """Everything the notifier needs to publish one stream record."""

    document_id: UUID
    event_type: ProgressEventType
    part_id: UUID | None = None
    stage: str | None = None
    message_key: str = ""
    message_params: MessageParams = field(default_factory=dict)
    error_code: DocumentErrorCode | None = None
    key_terms: tuple[str, ...] | None = None
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))
    generation_index: int | None = None
    legacy_message: str | None = None

    @classmethod
    def from_payload(cls, document_id: UUID, payload: ProgressPayload) -> ProgressEvent:
        return cls(
            document_id=document_id,
            event_type=ProgressEventType(payload["type"]),
            part_id=UUID(payload["part_id"]) if "part_id" in payload else None,
            stage=payload.get("stage"),
            message_key=payload.get("message_key", ""),
            message_params=payload.get("message_params", {}),
            error_code=DocumentErrorCode(payload["error_code"]) if "error_code" in payload else None,
            key_terms=tuple(payload["key_terms"]) if "key_terms" in payload else None,
            ts=datetime.fromisoformat(payload["ts"]),
            legacy_message=payload.get("message") if "message_key" not in payload else None,
        )

    def to_payload(self) -> ProgressPayload:
        payload: ProgressPayload = {
            "type": self.event_type.value,
            "ts": self.ts.isoformat(),
        }
        if self.legacy_message is not None:
            payload["message"] = self.legacy_message
        else:
            payload["message_key"] = self.message_key
            if self.message_params:
                payload["message_params"] = self.message_params
        if self.part_id is not None:
            payload["part_id"] = str(self.part_id)
        if self.stage is not None:
            payload["stage"] = self.stage
        if self.error_code is not None:
            payload["error_code"] = self.error_code.value
        if self.key_terms is not None:
            payload["key_terms"] = list(self.key_terms)
        return payload

    def to_json(self) -> str:
        return json.dumps(self.to_payload(), ensure_ascii=False)
