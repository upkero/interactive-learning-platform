"""Server-sent events for document progress."""

import re
from collections.abc import AsyncIterator
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request
from sse_starlette import EventSourceResponse, ServerSentEvent

from src.app.api.v1.dependencies.auth import CurrentUserDep
from src.app.api.v1.dependencies.progress import ProgressReaderDep
from src.app.api.v1.dependencies.services import DocumentQueryServiceDep
from src.app.api.v1.responses import error_responses
from src.app.contracts.progress import ProgressEventType

router = APIRouter(tags=["progress"])
_STREAM_ID = re.compile(r"(?:(?P<generation>[0-9]+):)?(?P<cursor>[0-9]+-[0-9]+)")


def _redis_cursor(event_id: str | None, generation_index: int | None) -> str | None:
    if not event_id or (match := _STREAM_ID.fullmatch(event_id)) is None:
        return None
    generation = match["generation"]
    expected = str(generation_index) if generation_index is not None else None
    return match["cursor"] if generation == expected else None


@router.get(
    "/documents/{document_id}/events",
    response_class=EventSourceResponse,
    operation_id="document_events",
    responses={
        200: {"content": {"text/event-stream": {}}},
        **error_responses(401, 404, 422, 500),
    },
)
async def document_events(
    document_id: UUID,
    request: Request,
    user: CurrentUserDep,
    documents: DocumentQueryServiceDep,
    reader: ProgressReaderDep,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    last_event_id_query: Annotated[str | None, Query(alias="last_event_id")] = None,
    locale: Annotated[Literal["ru", "en"] | None, Query()] = None,
) -> EventSourceResponse:
    readable = await documents.get_readable(user_id=user.id, document_id=document_id)
    document = readable.document
    generation_index = document.progress_generation_index
    cursor = (
        _redis_cursor(last_event_id, generation_index) or _redis_cursor(last_event_id_query, generation_index) or "0-0"
    )

    async def events() -> AsyncIterator[ServerSentEvent]:
        async for entry in reader.follow(
            document_id,
            cursor,
            finished_status=document.status,
            locale=locale or readable.owner_locale,
            run_outcome=readable.run_outcome,
            generation_start_index=document.generation_start_index,
            generation_index=generation_index,
        ):
            if await request.is_disconnected():
                return
            event_id = entry.id if generation_index is None else f"{generation_index}:{entry.id}"
            yield ServerSentEvent(id=event_id, event=entry.type, data=entry.data, retry=3000)
            if entry.type == ProgressEventType.DOCUMENT_DONE.value:
                return

    return EventSourceResponse(
        events(),
        ping=15,
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
