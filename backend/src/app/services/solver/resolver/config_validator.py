"""ConfigValidator: validates widget configurations (story 2.4.4).

The check has three steps in a fixed order:

1. the parameters are validated against the JSON Schema of the primitive
   (Draft 2020-12);
2. the mode is checked against the modes of the primitive;
3. only when the schema and the mode are clean, the cheap model compares
   the configuration with the intent.

The issues of a failed check are the input of the single repair attempt of
``ConfigAssembler.fix``.
"""

import logging
from dataclasses import dataclass

from jsonschema import Draft202012Validator

from src.app.contracts.llm.llm_message import LLMMessage
from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.system_block import SystemBlock
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.llm.structured import call_structured
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader
from src.app.services.solver.resolver.llm_outputs import IntentCheck
from src.app.services.solver.resolver.prompts import (
    INTENT_CHECK_SYSTEM_PROMPT,
    render_intent_check_prompt,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Result of configuration validation."""

    ok: bool
    issues: list[str]


class ConfigValidator:
    """Validates configurations: jsonschema, mode, then intent."""

    def __init__(
        self,
        cheap_llm: LLMClient,
        catalog: PrimitiveCatalogLoader,
    ) -> None:
        self._llm = cheap_llm
        self._catalog = catalog

    async def check(
        self,
        directive: MainPassDirective,
        config: ValidConfig,
    ) -> ValidationResult:
        """Full validation: schema + mode + intent (the intent only if the schema is clean)."""
        record = await self._catalog.get_primitive(config.primitive_id)
        if record is None:
            return ValidationResult(ok=False, issues=[f"primitive {config.primitive_id} is not in the catalog"])

        schema_issues = self._schema_issues(record.params_schema, config.params)
        if schema_issues:
            return ValidationResult(ok=False, issues=schema_issues)

        if record.modes and config.mode not in record.modes:
            allowed = ", ".join(record.modes)
            return ValidationResult(ok=False, issues=[f"mode {config.mode} is not allowed; expected one of: {allowed}"])

        return await self._check_intent(directive, config)

    @staticmethod
    def _schema_issues(schema: dict[str, object], params: dict[str, object]) -> list[str]:
        validator = Draft202012Validator(schema)
        issues: list[str] = []
        for error in validator.iter_errors(params):
            path = ".".join(str(part) for part in error.path)
            issues.append(f"{path}: {error.message}" if path else error.message)
        return issues

    async def _check_intent(
        self,
        directive: MainPassDirective,
        config: ValidConfig,
    ) -> ValidationResult:
        try:
            verdict = await call_structured(
                self._llm,
                LLMRequest(
                    purpose="config_check",
                    messages=(LLMMessage(role="user", content=render_intent_check_prompt(directive, config)),),
                    system=(SystemBlock(text=INTENT_CHECK_SYSTEM_PROMPT, cache=True),),
                ),
                IntentCheck,
            )
        except Exception as exc:
            logger.warning("ConfigValidator: the config_check call failed: %s", exc)
            raise

        if not verdict.matches:
            issues = verdict.issues or ["the configuration does not match the intent"]
            return ValidationResult(ok=False, issues=issues)
        return ValidationResult(ok=True, issues=[])


__all__ = ["ConfigValidator", "ValidationResult"]
