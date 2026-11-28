"""CodegenRequest contract - input for code generation.

Defines the request structure for generating widgets from design directives.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class CodegenRequest:
    """Request to generate a widget from a design directive.

    Attributes:
        part_id: UUID of the content part being synthesized.
        directive_ref: Reference to the design directive (intent description).
        intent: The intent/goal of the widget (what it should do).
        source_fragment: The text, image, or data that should be visualized.
        mode: Generation mode - watch (animation), steps (interactive), or predict (question/answer).
        locale: Language code for labels (e.g., "en", "ru").
        params_hint_json: JSON schema hint for expected parameters.
    """

    part_id: str
    directive_ref: str
    intent: str
    source_fragment: str
    mode: Literal["watch", "steps", "predict"]
    locale: str
    params_hint_json: str


def validate_params_hint(value: str) -> dict[str, object]:
    """Validate and parse params_hint_json.

    Args:
        value: JSON string to validate.

    Returns:
        Parsed dict.

    Raises:
        ValueError: If JSON is invalid or not a dict.
    """
    import json

    try:
        parsed = json.loads(value)
        if not isinstance(parsed, dict):
            raise ValueError("params_hint_json must be a JSON object")
        return parsed
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in params_hint_json: {e}") from e
