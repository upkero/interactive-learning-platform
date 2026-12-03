"""Storage contract for a pending widget usage."""

from dataclasses import asdict, dataclass
from typing import Self, cast, get_args

from pydantic import JsonValue

from src.app.contracts.pipeline.outcomes import WidgetFallback
from src.app.contracts.solver.main_pass import MainPassDirective, PrimitiveMode


@dataclass(frozen=True, slots=True)
class PendingWidgetParams:
    """The directive to resolve and the number of retries that already timed out."""

    directive: MainPassDirective
    attempts: int = 0

    @classmethod
    def from_payload(cls, value: object, *, directive_ref: str) -> Self:
        """Validate the persisted retry fields, accepting legacy rows without attempts."""
        if not isinstance(value, dict):
            raise ValueError("Pending widget params must be an object")
        raw = value.get("directive")
        if not isinstance(raw, dict) or raw.get("ref") != directive_ref or raw.get("kind") != "widget":
            raise ValueError("Pending widget directive must match the widget slot")

        intent, source_span = raw.get("intent"), raw.get("source_span")
        if not isinstance(intent, str) or not isinstance(source_span, str):
            raise ValueError("Pending widget directive requires string intent and source_span")

        primitive_hint = _text_hint(raw.get("primitive_hint"))
        params_hint = _text_hint(raw.get("params_hint"))
        mode_hint = _text_hint(raw.get("mode_hint"))
        if mode_hint is not None and mode_hint not in get_args(PrimitiveMode):
            raise ValueError("Invalid pending widget mode hint")
        if raw.get("image_id") is not None:
            raise ValueError("Image id is only allowed on an image directive")

        attempts = value.get("attempts", 0)
        if type(attempts) is not int or attempts < 0:
            raise ValueError("Pending widget attempts must be a nonnegative integer")

        return cls(
            directive=MainPassDirective(
                ref=directive_ref,
                kind="widget",
                intent=intent,
                source_span=source_span,
                primitive_hint=primitive_hint,
                mode_hint=cast(PrimitiveMode | None, mode_hint),
                params_hint=params_hint,
            ),
            attempts=attempts,
        )

    def to_payload(self, fallback: WidgetFallback | None, *, directive_ref: str) -> dict[str, JsonValue]:
        """Serialize the retry state using the same validation as the read path."""
        payload: dict[str, JsonValue] = {
            "directive": dict(asdict(self.directive)),
            "attempts": self.attempts,
            "fallback": fallback.to_content() if fallback else None,
        }
        self.from_payload(payload, directive_ref=directive_ref)
        return payload


def _text_hint(value: object) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError("Pending widget hints must be strings or null")
    return value
