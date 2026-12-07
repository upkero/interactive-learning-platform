"""Pydantic response schemas for code generation.

Defines the response structures for LLM calls:
- GeneratedWidget and GeneratedWidgetProgram: legacy TSX and declarative outputs
- JudgeIssue: Issue identified by the judge
- JudgeVerdict: Verdict from the judge with acceptance status
- DesignCatalog: Design-system catalog used by the prompts
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Self

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, Field, field_validator, model_validator
from referencing import Registry
from referencing.exceptions import Unresolvable

_BACKEND_ROOT: Path = Path(__file__).resolve().parents[5]
DEFAULT_DESIGN_CATALOG_PATH: Path = _BACKEND_ROOT / "resources" / "catalog.json"

type IssueSeverity = Literal["blocker", "major", "minor"]


class _GeneratedWidgetMetadata(BaseModel, extra="forbid"):
    """Parameter and localization metadata shared by both generator formats.

    Attributes:
        params_schema_json: JSON Schema definition for widget parameters.
        usage_params_json: Parameters for this specific intent (must validate against params_schema).
        extra_param_sets_json: 0-2 additional parameter sets for testing (must validate against params_schema).
        labels_json: Record of string keys to label texts in the response locale.
    """

    params_schema_json: str = Field(description="JSON Schema for params validation")
    usage_params_json: str = Field(description="Params for this intent, validates against schema")
    extra_param_sets_json: str = Field(description="0-2 extra param sets for testing, validates against schema")
    labels_json: str = Field(description="Record<string, string> of label texts")

    # Parsed payloads, cached after validation.
    _params_schema: dict[str, Any] | None = None
    _usage_params: dict[str, Any] | None = None
    _extra_param_sets: list[dict[str, Any]] | None = None
    _labels: dict[str, str] | None = None

    @field_validator("params_schema_json")
    @classmethod
    def validate_params_schema(cls, v: str) -> str:
        """Validate that params_schema_json is a valid JSON Schema object."""
        try:
            parsed = json.loads(v)
        except json.JSONDecodeError as e:
            raise ValueError(f"params_schema_json: invalid JSON: {e}") from e

        if not isinstance(parsed, dict):
            raise ValueError("params_schema_json: must be a JSON object (schema)")

        try:
            Draft202012Validator.check_schema(parsed)
        except SchemaError as e:
            raise ValueError(f"params_schema_json: invalid JSON Schema: {e.message}") from e

        return v

    @model_validator(mode="after")
    def validate_payloads(self) -> Self:
        """Validate usage params, extra param sets and labels against the schema."""
        schema = json.loads(self.params_schema_json)
        usage_params = self._parse_object(self.usage_params_json, "usage_params_json")
        validate_against_schema(usage_params, schema)

        extra_sets = self._parse_array(self.extra_param_sets_json, "extra_param_sets_json")
        if len(extra_sets) > 2:
            raise ValueError("extra_param_sets_json: maximum 2 extra parameter sets allowed")
        for param_set in extra_sets:
            validate_against_schema(param_set, schema)

        labels = self._parse_object(self.labels_json, "labels_json")
        for key, value in labels.items():
            if not isinstance(value, str):
                raise ValueError(f"labels_json: value for key '{key}' must be a string, got {type(value).__name__}")

        self._params_schema = schema
        self._usage_params = usage_params
        self._extra_param_sets = extra_sets
        self._labels = labels
        return self

    @staticmethod
    def _parse_object(payload_json: str, field_name: str) -> dict[str, Any]:
        """Parse a JSON object payload."""
        try:
            parsed = json.loads(payload_json)
        except json.JSONDecodeError as e:
            raise ValueError(f"{field_name}: invalid JSON: {e}") from e
        if not isinstance(parsed, dict):
            raise ValueError(f"{field_name}: must be a JSON object")
        return parsed

    @staticmethod
    def _parse_array(payload_json: str, field_name: str) -> list[dict[str, Any]]:
        """Parse a JSON array payload of objects."""
        try:
            parsed = json.loads(payload_json)
        except json.JSONDecodeError as e:
            raise ValueError(f"{field_name}: invalid JSON: {e}") from e
        if not isinstance(parsed, list):
            raise ValueError(f"{field_name}: must be a JSON array")
        for index, item in enumerate(parsed):
            if not isinstance(item, dict):
                raise ValueError(f"{field_name}[{index}]: must be an object")
        return parsed

    @property
    def params_schema(self) -> dict[str, Any]:
        """Parsed params schema."""
        assert self._params_schema is not None
        return self._params_schema

    @property
    def usage_params(self) -> dict[str, Any]:
        """Parsed usage parameters."""
        assert self._usage_params is not None
        return self._usage_params

    @property
    def extra_param_sets(self) -> list[dict[str, Any]]:
        """Parsed extra parameter sets."""
        assert self._extra_param_sets is not None
        return self._extra_param_sets

    @property
    def labels(self) -> dict[str, str]:
        """Parsed labels."""
        assert self._labels is not None
        return self._labels

    def param_sets(self) -> list[dict[str, Any]]:
        """All parameter sets to render: usage parameters first, then the extra ones."""
        return [self.usage_params, *self.extra_param_sets]

    def param_sets_for_prompt(self) -> list[str]:
        """JSON texts of all parameter sets, for the judge prompt."""
        return [json.dumps(param_set, ensure_ascii=False) for param_set in self.param_sets()]


class GeneratedWidget(_GeneratedWidgetMetadata):
    """Legacy React component in TSX format."""

    source_tsx: str = Field(description="Generated React component in TSX format")

    @property
    def artifact_source(self) -> str:
        return self.source_tsx


class GeneratedWidgetProgram(_GeneratedWidgetMetadata):
    """Declarative widget program encoded as JSON text in the LLM output."""

    widget_program_json: str = Field(description="JSON text containing a single Grasp widget program, version 2")

    @property
    def artifact_source(self) -> str:
        return self.widget_program_json


type WidgetDraft = GeneratedWidget | GeneratedWidgetProgram


class JudgeIssue(BaseModel, extra="forbid"):
    """Issue identified by the judge during acceptance.

    Attributes:
        check_id: Checklist item ID (e.g., DS-03, SEM-01, RUNTIME).
        severity: Level of severity - blocker, major, or minor.
        message: What is wrong, referencing screenshot if applicable.
        fix_hint: What to change in the code.
    """

    check_id: str = Field(description="Checklist item ID, e.g. DS-03 or SEM-01, or RUNTIME")
    severity: IssueSeverity = Field(description="Issue severity level")
    message: str = Field(description="What is wrong, referencing screenshots if relevant")
    fix_hint: str = Field(description="What to change in the code to fix the issue")


class JudgeVerdict(BaseModel, extra="forbid"):
    """Verdict from the judge reviewing a generated widget.

    Attributes:
        accept: Whether the model accepted the widget.
        issues: List of issues found (empty if accepted).
    """

    accept: bool = Field(description="Whether to accept this widget")
    issues: list[JudgeIssue] = Field(default_factory=list, description="Issues found during review")

    @property
    def accepted(self) -> bool:
        """Accept only when the model accepted and no blocker/major issue was reported."""
        if not self.accept:
            return False
        return not any(issue.severity in ("blocker", "major") for issue in self.issues)


def validate_against_schema(data: dict[str, Any], schema: dict[str, Any]) -> None:
    """Validate data against a JSON Schema (Draft 2020-12).

    Args:
        data: The data to validate.
        schema: The JSON Schema to validate against.

    Raises:
        ValueError: If the schema is invalid or the data does not match it.
    """
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as e:
        raise ValueError(f"Invalid JSON Schema: {e.message}") from e

    try:
        # Generated schemas can resolve their own definitions without fetching external resources.
        validator = Draft202012Validator(schema, registry=Registry())
        errors = sorted(validator.iter_errors(data), key=lambda error: list(error.absolute_path))
    except Unresolvable as e:
        raise ValueError(f"Invalid JSON Schema reference: {e}") from e
    if not errors:
        return

    details = "; ".join(
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}" for error in errors[:5]
    )
    raise ValueError(f"JSON Schema validation error: {details}")


class ChecklistRule(BaseModel):
    """A single rule from the design checklist.

    Attributes:
        id: Stable identifier for the rule.
        severity: Severity level - blocker, major, or minor.
        rule: The rule text for the model.
    """

    id: str = Field(description="Stable rule ID, e.g., DS-01")
    severity: IssueSeverity = Field(description="Severity level")
    rule: str = Field(description="Rule text for the model")


class DesignCatalogDesign(BaseModel, extra="ignore", populate_by_name=True):
    """Design section of the catalog."""

    checklist: list[ChecklistRule] = Field(default_factory=list)
    tokens: list[str] = Field(default_factory=list)
    ui_exports: list[str] = Field(default_factory=list, alias="uiExports")


class DesignCatalog(BaseModel, populate_by_name=True):
    """Design system catalog loaded from catalog.json.

    Contains checklist rules, CSS tokens, and UI component exports.
    """

    catalogVersion: int = Field(ge=1, description="Catalog schema version")
    design: DesignCatalogDesign = Field(description="Design system configuration")
    primitives: list[Any] = Field(default_factory=list)

    @property
    def token_names(self) -> list[str]:
        """Names of the CSS tokens available to generated widgets."""
        return self.design.tokens

    @property
    def ui_components(self) -> list[str]:
        """Names of the allowed UI components."""
        return self.design.ui_exports

    @property
    def checklist(self) -> list[ChecklistRule]:
        """Design-system checklist rules."""
        return self.design.checklist


def load_design_catalog(catalog_path: Path | str | None = None) -> DesignCatalog:
    """Load and validate the design catalog.

    Args:
        catalog_path: Path to catalog.json; the bundled backend copy by default.

    Returns:
        Validated DesignCatalog instance.

    Raises:
        ValueError: If the catalog is invalid or a checklist rule ID is unstable.
    """
    path = Path(catalog_path) if catalog_path is not None else DEFAULT_DESIGN_CATALOG_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    catalog = DesignCatalog.model_validate(data)

    for rule in catalog.design.checklist:
        if not rule.id.replace("-", "").replace("_", "").isalnum():
            raise ValueError(f"Invalid checklist rule ID: {rule.id}")

    return catalog


@dataclass(frozen=True, slots=True)
class CodegenResult:
    """Result of a successful code generation attempt.

    Attributes:
        draft: The generated widget with its artifact and metadata.
        compiled_js: The compiled JavaScript for a legacy React widget.
        attempts: Number of attempts made (1-indexed).
        verdict: The judge's verdict for the accepted attempt.
        screenshots_png_base64: Screenshots of the accepted attempt. The
            resolver (story 2.4) needs one of them to describe the new widget
            for the search index.
        widget_program: The validated declarative artifact for a JSON widget.
    """

    draft: WidgetDraft
    compiled_js: str | None
    attempts: int
    verdict: JudgeVerdict
    screenshots_png_base64: tuple[str, ...] = ()
    widget_program: dict[str, object] | None = None
