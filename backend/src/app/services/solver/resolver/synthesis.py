"""Synthesis branch of the resolver: the generator of story 2.5 behind the seam
of story 2.4.

The resolver knows one seam: it asks for a code widget of one directive and
gets the id of the saved widget with its parameters back. The generator of
story 2.5 speaks a different contract: it takes a ``CodegenRequest`` and
returns a draft with the TSX source, the compiled JavaScript, the screenshots
and the verdict of the judge. This module is the adapter between the two
contracts:

1. build the ``CodegenRequest`` from the context of the resolver;
2. call the generator and wait for an accepted result;
3. save the accepted component in the widget library;
4. hand the id and the parameters back to the resolver.

The resolver describes the new code widget itself (as it does for a new
configuration widget), so the adapter only passes the source and the first
screenshot of the sandbox along with the saved widget.
"""

import json
import logging
from typing import Literal, Protocol

from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.solver.resolve import ResolveRequest
from src.app.services.solver.codegen.schemas import CodegenResult
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.resolver.resolver import GeneratedWidget

logger = logging.getLogger(__name__)

CodegenMode = Literal["watch", "steps", "predict"]


class CodegenGenerator(Protocol):
    """Contract of the generator of story 2.5 that the adapter calls.

    The concrete implementation is ``CodeGenerator`` of story 2.5; the
    protocol keeps the adapter independent of it.
    """

    async def generate(self, request: CodegenRequest) -> CodegenResult | None: ...


# The resolver knows five primitive modes, the sandbox of story 2.5 renders
# three of them. "break" is a process broken into parts, so it is rendered as
# steps; "tweak" and a missing hint are rendered as steps as well.
MODE_BY_PRIMITIVE_MODE: dict[str, CodegenMode] = {
    "watch": "watch",
    "steps": "steps",
    "predict": "predict",
    "break": "steps",
    "tweak": "steps",
}
DEFAULT_CODEGEN_MODE: CodegenMode = "steps"


def build_codegen_request(request: ResolveRequest) -> CodegenRequest:
    """Build the request of story 2.5 from the context of the resolver.

    The directive carries the intent and the fragment the widget must show;
    the part id and the locale come from the request itself.
    """
    directive = request.directive
    return CodegenRequest(
        part_id=str(request.part_id),
        directive_ref=directive.ref,
        intent=directive.intent,
        source_fragment=directive.source_span,
        mode=MODE_BY_PRIMITIVE_MODE.get(directive.mode_hint or "", DEFAULT_CODEGEN_MODE),
        locale=request.locale,
        params_hint_json=params_hint_json(directive.params_hint),
    )


def params_hint_json(params_hint: str | None) -> str:
    """Turn the free-text hint of a directive into a JSON object.

    The contract of story 2.5 expects a JSON object. A hint that already is
    one is kept as it is; any other text is carried as the ``hint`` key, so
    that nothing the model wrote is lost.
    """
    if not params_hint:
        return "{}"
    try:
        parsed = json.loads(params_hint)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        return json.dumps(parsed, ensure_ascii=False)
    return json.dumps({"hint": params_hint}, ensure_ascii=False)


class CodegenSynthesizer:
    """Adapter: the generator of story 2.5 behind the seam of the resolver."""

    def __init__(
        self,
        *,
        generator: CodegenGenerator,
        library: WidgetLibrary,
    ) -> None:
        """Store the generator of story 2.5 and the library of story 2.4."""
        self._generator = generator
        self._library = library

    async def generate(self, request: ResolveRequest) -> GeneratedWidget | None:
        """Generate a code widget and save it in the library.

        Returns ``None`` when the generator did not accept a widget: the
        resolver falls back to the original picture or to the text then.
        """
        codegen_request = build_codegen_request(request)
        result = await self._generator.generate(codegen_request)
        if result is None:
            logger.info(
                "The generator did not accept a widget for %s.",
                codegen_request.directive_ref,
            )
            return None

        compiled_js = result.compiled_js
        if result.widget_program is None and (not compiled_js or not compiled_js.strip()):
            # A code widget without the compiled JavaScript cannot be stored:
            # the table requires both the source and the compiled module.
            logger.warning(
                "The accepted widget of %s has no compiled JavaScript.",
                codegen_request.directive_ref,
            )
            return None

        params = dict(result.draft.usage_params)
        widget_id = await self._library.save_code(
            primitive_id=None,
            mode=codegen_request.mode,
            params=params,
            source_tsx=result.draft.artifact_source if result.widget_program is None else None,
            compiled_js=compiled_js,
            labels=dict(result.draft.labels),
            version=1,
            part_id=request.part_id,
            **({"widget_program": result.widget_program} if result.widget_program is not None else {}),
        )
        logger.info(
            "Saved the generated widget %s of %s.",
            widget_id,
            codegen_request.directive_ref,
        )
        return GeneratedWidget(
            widget_id=widget_id,
            params=params,
            source_tsx=result.draft.artifact_source,
            screenshot_base64=first_screenshot(result),
        )


def first_screenshot(result: CodegenResult) -> str | None:
    """Return the first screenshot of the sandbox run, if there is one."""
    if not result.screenshots_png_base64:
        return None
    return result.screenshots_png_base64[0]


__all__ = [
    "DEFAULT_CODEGEN_MODE",
    "MODE_BY_PRIMITIVE_MODE",
    "CodegenGenerator",
    "CodegenMode",
    "CodegenSynthesizer",
    "build_codegen_request",
    "first_screenshot",
    "params_hint_json",
]
