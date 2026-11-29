"""ConfigAssembler: builds, adapts and fixes widget configurations (2.4.2, 2.4.3).

The assembler owns the calls to the main model. It reads the primitive
catalog from the ``primitives`` table, renders the schemas of the chosen
primitives into the prompt and turns the model's ``ConfigDraft`` into a
``ValidConfig``. Schema and mode validation belong to ``ConfigValidator``
(story 2.4.4); the assembler only parses the answer, so a wrong answer
reaches the validator and can be repaired once.
"""

import json
import logging
import math
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from src.app.contracts.llm.llm_message import LLMMessage
from src.app.contracts.llm.llm_request import LLMPurpose, LLMRequest
from src.app.contracts.llm.system_block import SystemBlock
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.solver.widget_candidate import WidgetCandidate
from src.app.contracts.widgets import PrimitiveRecord, WidgetKind
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.llm.structured import call_structured
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader
from src.app.services.solver.resolver.llm_outputs import CodeAdaptDraft, ConfigDraft
from src.app.services.solver.resolver.prompts import (
    CODE_ADAPT_SYSTEM_PROMPT,
    CONFIG_ADAPT_SYSTEM_PROMPT,
    CONFIG_BUILD_SYSTEM_PROMPT,
    CONFIG_FIX_SYSTEM_PROMPT,
    render_code_adapt_prompt,
    render_config_adapt_prompt,
    render_config_build_prompt,
    render_config_fix_prompt,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class InvalidConfigDraft:
    """A model answer and the local validation error to pass to the repair step."""

    draft: ConfigDraft
    issues: list[str]


class ConfigAssembler:
    """Builds widget configurations from primitives using the main LLM."""

    def __init__(
        self,
        main_llm: LLMClient,
        catalog: PrimitiveCatalogLoader,
    ) -> None:
        self._llm = main_llm
        self._catalog = catalog

    async def build(self, directive: MainPassDirective) -> ValidConfig | InvalidConfigDraft | None:
        """Build a configuration from the catalog.

        A primitive hint narrows the prompt to that primitive; otherwise the
        whole catalog is shown. ``primitive_id = null`` in the answer means
        "no primitive can express this intent" and returns ``None``.
        """
        records = await self._catalog.get()
        candidates = self._records_for(directive, records.records)
        if not candidates:
            logger.warning("ConfigAssembler: the primitive catalog is empty.")
            return None

        prompt = render_config_build_prompt(
            directive,
            {record.id: record.params_schema for record in candidates},
            {record.id: record.description for record in candidates},
            {record.id: record.modes for record in candidates},
            directive.params_hint,
        )

        draft = await self._call(prompt, CONFIG_BUILD_SYSTEM_PROMPT, ConfigDraft, purpose="config_build")
        return await self._to_valid_config(draft)

    async def adapt(
        self,
        candidate: WidgetCandidate,
        directive: MainPassDirective,
    ) -> ValidConfig | None:
        """Adapt the parameters of a found widget to the new fragment (2.4.2).

        The parameters of the candidate are the example for the model. Code
        widgets have a fixed parameter shape which the resolver checks.
        """
        if candidate.kind is WidgetKind.CODE:
            code_draft = await self._call(
                render_code_adapt_prompt(directive, candidate),
                CODE_ADAPT_SYSTEM_PROMPT,
                CodeAdaptDraft,
                purpose="config_build",
            )
            if code_draft.params_json is None:
                return None
            try:
                params = _parse_params(code_draft.params_json)
            except ValueError:
                return None
            return ValidConfig(
                primitive_id=candidate.primitive_id or "",
                mode=candidate.mode or "",
                params=params,
                primitive_version=1,
                params_json=code_draft.params_json,
            )

        primitive_id = candidate.primitive_id
        if primitive_id is None:
            return None
        record = await self._catalog.get_primitive(primitive_id)
        if record is None:
            logger.warning("ConfigAssembler: primitive %s is not in the catalog.", primitive_id)
            return None

        prompt = render_config_adapt_prompt(directive, record, candidate.params or {}, mode=candidate.mode)
        draft = await self._call(prompt, CONFIG_ADAPT_SYSTEM_PROMPT, ConfigDraft, purpose="config_build")
        config = await self._to_valid_config(draft)
        return config if isinstance(config, ValidConfig) else None

    async def fix(
        self,
        directive: MainPassDirective,
        previous: ConfigDraft,
        issues: list[str],
    ) -> ValidConfig | InvalidConfigDraft | None:
        """Fix a configuration based on validation issues (exactly one attempt)."""
        record = await self._catalog.get_primitive(previous.primitive_id or "")
        records = (record,) if record is not None else (await self._catalog.get()).records
        context = render_config_build_prompt(
            directive,
            {item.id: item.params_schema for item in records},
            {item.id: item.description for item in records},
            {item.id: item.modes for item in records},
            directive.params_hint,
        )
        fix_prompt = render_config_fix_prompt(previous, issues, context)

        draft = await self._call(
            fix_prompt,
            CONFIG_FIX_SYSTEM_PROMPT,
            ConfigDraft,
            purpose="config_fix",
        )
        return await self._to_valid_config(draft)

    async def primitive_record(self, primitive_id: str) -> PrimitiveRecord | None:
        """Return the catalog record of a primitive, or ``None``."""
        return await self._catalog.get_primitive(primitive_id)

    async def _call[Draft: BaseModel](
        self,
        prompt: str,
        system_prompt: str,
        schema: type[Draft],
        *,
        purpose: LLMPurpose,
    ) -> Draft:
        try:
            return await call_structured(
                self._llm,
                LLMRequest(
                    purpose=purpose,
                    messages=(LLMMessage(role="user", content=prompt),),
                    system=(SystemBlock(text=system_prompt, cache=True),),
                ),
                schema,
            )
        except Exception as exc:
            logger.warning("ConfigAssembler: the %s call failed: %s", purpose, exc)
            raise

    def _records_for(
        self,
        directive: MainPassDirective,
        records: tuple[PrimitiveRecord, ...],
    ) -> tuple[PrimitiveRecord, ...]:
        hint = directive.primitive_hint
        if hint is None:
            return records
        matching = tuple(record for record in records if record.id == hint)
        if matching:
            return matching
        logger.info("ConfigAssembler: primitive hint %s is unknown; the whole catalog is used.", hint)
        return records

    async def _to_valid_config(self, draft: ConfigDraft) -> ValidConfig | InvalidConfigDraft | None:
        """Turn a model answer into a configuration candidate.

        Only the JSON syntax, the primitive and the mode are checked here;
        the JSON Schema of the parameters is checked by ``ConfigValidator``.
        """
        primitive_id = draft.primitive_id
        if primitive_id is None:
            return None
        record = await self._catalog.get_primitive(primitive_id)
        if record is None:
            return InvalidConfigDraft(draft, [f"Primitive {primitive_id} is not in the catalog."])

        mode = draft.mode if draft.mode is not None else (record.modes[0] if record.modes else "")
        if record.modes and mode not in record.modes:
            return InvalidConfigDraft(
                draft, [f"Mode {mode!r} is not allowed for {primitive_id}. Use one of {record.modes}."]
            )

        try:
            params = _parse_params(draft.params_json)
        except ValueError as exc:
            return InvalidConfigDraft(draft, [str(exc)])

        try:
            version = int(record.version)
        except ValueError:
            version = 1

        return ValidConfig(
            primitive_id=primitive_id,
            mode=mode,
            params=params,
            primitive_version=version,
            params_json=draft.params_json,
        )


def _parse_params(params_json: str) -> dict[str, Any]:
    try:
        params = json.loads(params_json, parse_float=_parse_finite_float, parse_constant=_parse_finite_float)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid params_json: {exc.msg} at line {exc.lineno}, column {exc.colno}.") from exc
    if not isinstance(params, dict):
        raise ValueError("params_json must decode to a JSON object.")
    return params


def _parse_finite_float(token: str) -> float:
    """Reject non-JSON constants and exponents that overflow a float."""
    number = float(token)
    if not math.isfinite(number):
        raise ValueError("params_json must contain only finite numbers.")
    return number


__all__ = ["ConfigAssembler", "InvalidConfigDraft"]
