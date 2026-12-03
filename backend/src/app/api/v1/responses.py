"""OpenAPI declarations for the errors an operation can return."""

from src.app.schemas.errors import ErrorResponse

# Python versions before 3.13 use the older reason phrases for these statuses.
_REASON_PHRASES = {413: "Content Too Large", 422: "Unprocessable Content"}


def error_responses(*statuses: int) -> dict[int | str, dict[str, object]]:
    return {
        status: {
            "model": ErrorResponse,
            **({"description": _REASON_PHRASES[status]} if status in _REASON_PHRASES else {}),
        }
        for status in statuses
    }
