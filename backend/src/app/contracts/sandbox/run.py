"""Request and result contracts for sandbox widget execution.

These frozen dataclasses define the internal contract for rendering widgets
in the isolated Chromium environment of story 1.11.
"""

import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Literal

from src.app.contracts.llm.image_part import ImagePart

MAX_WIDGET_PROGRAM_BYTES = 32 * 1024


def validate_widget_program_transport(program: dict[str, object]) -> None:
    """Validate the transport envelope before the renderer checks the grammar."""
    if not isinstance(program, dict) or type(program.get("version")) is not int or program["version"] != 2:
        raise ValueError("widget_program must be an object with version 2")
    try:
        encoded = json.dumps(program, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("widget_program must be finite JSON data") from exc
    if len(encoded) > MAX_WIDGET_PROGRAM_BYTES:
        raise ValueError(f"widget_program must fit in {MAX_WIDGET_PROGRAM_BYTES} bytes")


@dataclass(frozen=True, slots=True)
class SandboxRunRequest:
    """Request to render a widget in the sandbox.

    Send either legacy TSX, which the sandbox compiles with esbuild, or a
    declarative widget program. The sandbox renders one light-theme screenshot
    per parameter set and the first set again in the dark theme.
    """

    source_tsx: str | None = None
    """The optional legacy TSX source code to compile and render."""

    param_sets: tuple[dict[str, object], ...] = field(default_factory=lambda: ({},))
    """Parameter sets to render; the service accepts at most three.

    The generator sends the usage parameters first and the extra test sets after
    them. Every set is rendered in the light theme, the first one also in the dark
    theme (design-system rule DS-02).
    """

    mode: Literal["watch", "steps", "predict"] = "predict"
    """Rendering mode of the widget:

    - watch: animation with a pause button;
    - steps: step-by-step navigation with the step number;
    - predict: a question with options, the answer is shown after the response.
    """

    labels: dict[str, str] = field(default_factory=dict)
    """Visible texts of the widget: the label keys and texts passed as the `labels` prop."""

    locale: str = "en"
    """Language of the labels, for example "en" or "ru"."""

    viewport_width: int = 800
    """Viewport width in pixels (default 800)."""

    viewport_height: int = 500
    """Viewport height in pixels (default 500)."""

    widget_program: dict[str, object] | None = None
    """The v2 declarative widget to validate and render."""

    def __post_init__(self) -> None:
        """Freeze the mutable payloads and validate the sandbox limits."""
        if (self.source_tsx is None) == (self.widget_program is None):
            raise ValueError("provide exactly one of source_tsx and widget_program")
        if self.source_tsx is not None and (
            not isinstance(self.source_tsx, str) or not 1 <= len(self.source_tsx) <= 500_000
        ):
            raise ValueError("source_tsx must contain 1 to 500000 characters")
        if self.widget_program is not None:
            validate_widget_program_transport(self.widget_program)
            object.__setattr__(self, "widget_program", deepcopy(self.widget_program))
        if self.mode not in ("watch", "steps", "predict"):
            raise ValueError("mode must be watch, steps or predict")
        if not isinstance(self.locale, str) or not 2 <= len(self.locale) <= 35:
            raise ValueError("locale must contain 2 to 35 characters")
        param_sets = tuple(self.param_sets) or ({},)
        if len(param_sets) > 3:
            raise ValueError("param_sets: the sandbox renders at most 3 parameter sets")
        if any(not isinstance(params, dict) for params in param_sets):
            raise ValueError("param_sets must contain objects")
        labels = dict(self.labels)
        if any(not isinstance(key, str) or not isinstance(value, str) for key, value in labels.items()):
            raise ValueError("labels must map strings to strings")
        if type(self.viewport_width) is not int or not 1 <= self.viewport_width <= 1920:
            raise ValueError("viewport_width must be an integer from 1 to 1920")
        if type(self.viewport_height) is not int or not 1 <= self.viewport_height <= 1080:
            raise ValueError("viewport_height must be an integer from 1 to 1080")
        object.__setattr__(self, "param_sets", tuple(dict(params) for params in param_sets))
        object.__setattr__(self, "labels", labels)


@dataclass(frozen=True, slots=True)
class SandboxRunResult:
    """Result of a sandbox compilation and rendering run.

    A failed compilation or a runtime error is reported as ``ok=False`` with the
    reason in ``console_errors``: infrastructure failures are raised as exceptions
    instead (sandbox unavailable, sandbox timeout).
    """

    ok: bool
    """True when the widget compiled and rendered without console errors."""

    compiled_js: str | None = None
    """The compiled ES module if the compilation succeeded, otherwise None."""

    console_errors: tuple[str, ...] = field(default_factory=tuple)
    """Compilation errors, runtime errors and blocked network requests."""

    screenshots_png_base64: tuple[str, ...] = field(default_factory=tuple)
    """Base64-encoded PNG screenshots: one per parameter set in the light theme,
    the last one is the first parameter set rendered in the dark theme."""

    timings: Mapping[str, float | list[float]] = field(default_factory=dict)
    """Timings reported by the sandbox, including total_ms and per-render render_ms."""

    widget_program: dict[str, object] | None = None
    """The declarative artifact validated and rendered by the sandbox."""

    def __post_init__(self) -> None:
        """Freeze the mutable payloads."""
        object.__setattr__(self, "console_errors", tuple(self.console_errors))
        object.__setattr__(self, "screenshots_png_base64", tuple(self.screenshots_png_base64))
        object.__setattr__(self, "timings", dict(self.timings))
        if self.widget_program is not None:
            object.__setattr__(self, "widget_program", deepcopy(self.widget_program))

    @property
    def images(self) -> tuple[ImagePart, ...]:
        """Return screenshot parts in the sandbox's original order."""
        return tuple(ImagePart(media_type="image/png", data_base64=shot) for shot in self.screenshots_png_base64)
