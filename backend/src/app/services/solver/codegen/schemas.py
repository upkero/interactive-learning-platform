"""Pydantic response schemas for code generation.

Defines the response structures for LLM calls:
- GeneratedWidget: Output from the generator (TSX + JSON metadata)
- JudgeIssue: Issue identified by the judge
- JudgeVerdict: Verdict from the judge with acceptance status
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

if TYPE_CHECKING:
    pass


class GeneratedWidget(BaseModel, extra="forbid"):
    """Generated widget output from the LLM.

    Attributes:
        source_tsx: The generated React component in TSX format.
        params_schema_json: JSON Schema definition for widget parameters.
        usage_params_json: Parameters for this specific intent (must validate against params_schema).
        extra_param_sets_json: 0-2 additional parameter sets for testing (must validate against params_schema).
        labels_json: Record of string keys to label texts in the response locale.
    """

    source_tsx: str = Field(description="Generated React component in TSX format")
    params_schema_json: str = Field(description="JSON Schema for params validation")
    usage_params_json: str = Field(description="Params for this intent, validates against schema")
    extra_param_sets_json: str = Field(description="0-2 extra parameter sets for testing, validates against schema")
    labels_json: str = Field(description="Record<string, string> of label texts")

    # Lazily computed parsed fields
    _params_schema: dict[str, Any] | None = None
    _usage_params: dict[str, Any] | None = None
    _extra_param_sets: list[dict[str, Any]] | None = None
    _labels: dict[str, str] | None = None

    @field_validator("params_schema_json")
    @classmethod
    def validate_params_schema(cls, v: str) -> str:
        """Validate that params_schema_json is valid JSON Schema object."""
        try:
            parsed = json.loads(v)
        except json.JSONDecodeError as e:
            raise ValueError(f"params_schema_json: invalid JSON: {e}") from e

        if not isinstance(parsed, dict):
            raise ValueError("params_schema_json: must be a JSON object (schema)")

        return v

    @model_validator(mode="after")
    def validate_usage_params_and_others(self) -> GeneratedWidget:
        """Validate usage_params_json, extra_param_sets_json, and labels_json."""
        # Validate usage_params
        try:
            parsed = json.loads(self.usage_params_json)
        except json.JSONDecodeError as e:
            raise ValueError(f"usage_params_json: invalid JSON: {e}") from e

        if not isinstance(parsed, dict):
            raise ValueError("usage_params_json: must be a JSON object")

        # Validate against params_schema
        schema = self.params_schema
        try:
            validate_against_schema(parsed, schema)
        except ValueError as e:
            raise ValueError(f"usage_params_json: validation error: {e}") from e

        # Validate extra_param_sets
        try:
            parsed_sets = json.loads(self.extra_param_sets_json)
        except json.JSONDecodeError as e:
            raise ValueError(f"extra_param_sets_json: invalid JSON: {e}") from e

        if not isinstance(parsed_sets, list):
            raise ValueError("extra_param_sets_json: must be a JSON array")

        if len(parsed_sets) > 2:
            raise ValueError("extra_param_sets_json: maximum 2 extra parameter sets allowed")

        for i, param_set in enumerate(parsed_sets):
            if not isinstance(param_set, dict):
                raise ValueError(f"extra_param_sets_json[{i}]: must be an object")
            try:
                validate_against_schema(param_set, schema)
            except ValueError as e:
                raise ValueError(f"extra_param_sets_json[{i}]: validation error: {e}") from e

        # Validate labels
        try:
            parsed_labels = json.loads(self.labels_json)
        except json.JSONDecodeError as e:
            raise ValueError(f"labels_json: invalid JSON: {e}") from e

        if not isinstance(parsed_labels, dict):
            raise ValueError("labels_json: must be a JSON object")

        for key, value in parsed_labels.items():
            if not isinstance(value, str):
                raise ValueError(f"labels_json: value for key '{key}' must be a string, got {type(value).__name__}")

        return self

    # Typed helpers
    @property
    def params_schema(self) -> dict[str, Any]:
        """Get parsed params_schema as dict."""
        if self._params_schema is None:
            self._params_schema = json.loads(self.params_schema_json)
        return self._params_schema

    @property
    def usage_params(self) -> dict[str, Any]:
        """Get parsed usage_params as dict."""
        if self._usage_params is None:
            self._usage_params = json.loads(self.usage_params_json)
        return self._usage_params

    @property
    def extra_param_sets(self) -> list[dict[str, Any]]:
        """Get parsed extra_param_sets as list of dicts."""
        if self._extra_param_sets is None:
            self._extra_param_sets = json.loads(self.extra_param_sets_json)
        return self._extra_param_sets

    @property
    def labels(self) -> dict[str, str]:
        """Get parsed labels as dict[str, str]."""
        if self._labels is None:
            self._labels = json.loads(self.labels_json)
        return self._labels

    def param_sets_for_prompt(self) -> list[str]:
        """Get list of JSON strings for prompt (usage + extras)."""
        result = [self.usage_params_json]
        for extra_set in self.extra_param_sets:
            result.append(json.dumps(extra_set))
        return result

    def param_set_names(self) -> list[str]:
        """Get list of param set names for display."""
        names = ["Default"]
        for i in range(len(self.extra_param_sets)):
            names.append(f"Test {i + 2}")
        return names


class JudgeIssue(BaseModel, extra="forbid"):
    """Issue identified by the judge during acceptance.

    Attributes:
        check_id: Checklist item ID (e.g., DS-03, SEM-01, RUNTIME).
        severity: Level of severity - blocker, major, or minor.
        message: What is wrong, referencing screenshot if applicable.
        fix_hint: What to change in the code.
    """

    check_id: str = Field(description="Checklist item ID, e.g. DS-03 or SEM-01, or RUNTIME")
    severity: Literal["blocker", "major", "minor"] = Field(description="Issue severity level")
    message: str = Field(description="What is wrong, referencing screenshots if relevant")
    fix_hint: str = Field(description="What to change in the code to fix the issue")


class JudgeVerdict(BaseModel, extra="forbid"):
    """Verdict from the judge reviewing a generated widget.

    Attributes:
        accept: Whether to accept the widget without modifications.
        issues: List of issues found (empty if accepted).
    """

    accept: bool = Field(description="Whether to accept this widget")
    issues: list[JudgeIssue] = Field(default_factory=list, description="Issues found during review")

    @property
    def accepted(self) -> bool:
        """Check if the widget is fully accepted (no blocker/major issues).

        Returns True if accept=True and no issues have blocker or major severity.
        """
        if not self.accept:
            return False
        return not any(i.severity in ("blocker", "major") for i in self.issues)


# --- Helper functions ---


def validate_against_schema(data: dict[str, Any], schema: dict[str, Any]) -> None:
    """Validate data against a JSON Schema.

    Args:
        data: The data to validate.
        schema: The JSON Schema to validate against.

    Raises:
        ValueError: If validation fails.
    """
    try:
        # Import jsonschema here to avoid hard dependency
        from jsonschema import ValidationError as JsonSchemaValidationError
        from jsonschema import validate

        # Create a validator that catches errors
        validate(instance=data, schema=schema)
    except ImportError:
        # jsonschema not available, skip validation
        pass
    except JsonSchemaValidationError as e:
        raise ValueError(f"JSON Schema validation error: {e.message}") from e


def build_params_schema_validator(
    schema_json: str,
) -> type[BaseModel]:
    """Build a Pydantic model for validating params against a schema.

    Args:
        schema_json: JSON Schema string.

    Returns:
        Pydantic model that validates objects against the schema.
    """
    schema = json.loads(schema_json)

    class ParamsModel(BaseModel, extra="forbid"):
        @model_validator(mode="before")
        @classmethod
        def validate_against_schema(cls, data: Any) -> Any:
            validate_against_schema(data, schema)
            return data

    return ParamsModel


def build_params_sets_validator(
    schema_json: str,
) -> type[BaseModel]:
    """Build a Pydantic model for validating parameter sets against a schema.

    Args:
        schema_json: JSON Schema string.

    Returns:
        Pydantic model that validates list of parameter sets.
    """
    params_model = build_params_schema_validator(schema_json)

    class ParamSetsModel(BaseModel, extra="forbid"):
        sets: list[Any] = Field(default_factory=list)

        @model_validator(mode="before")
        @classmethod
        def validate_sets(cls, data: Any) -> Any:
            if isinstance(data, list):
                for _i, item in enumerate(data):
                    params_model.model_validate(item)
                return data
            # Single object
            params_model.model_validate(data)
            return data

    return ParamSetsModel


def build_labels_validator() -> type[BaseModel]:
    """Build a Pydantic model for validating labels.

    Returns:
        Pydantic model that validates string -> string mapping.
    """

    class LabelsModel(BaseModel, extra="forbid"):
        @model_validator(mode="before")
        @classmethod
        def validate_labels(cls, data: Any) -> Any:
            if isinstance(data, dict):
                for key, value in data.items():
                    if not isinstance(value, str):
                        raise ValueError(f"label value for '{key}' must be string")
                return data
            raise ValueError("labels must be an object")

    return LabelsModel


# --- Design Catalog types ---


class ChecklistRule(BaseModel):
    """A single rule from the design checklist.

    Attributes:
        id: Stable identifier for the rule.
        severity: severity level - blocker, major, or minor.
        rule: The rule text for the model.
    """

    id: str = Field(description="Stable rule ID, e.g., DS-01")
    severity: Literal["blocker", "major", "minor"] = Field(description="Severity level")
    rule: str = Field(description="Rule text for the model")


class DesignCatalog(BaseModel, populate_by_name=True):
    """Design system catalog loaded from catalog.json.

    Contains checklist rules, CSS tokens, and UI component exports.
    """

    catalogVersion: int = Field(ge=1, description="Catalog schema version")
    design: DesignCatalogDesign = Field(description="Design system configuration")
    primitives: list[Any] = Field(default_factory=list)  # Extra field from catalog.json

    @property
    def token_names(self) -> list[str]:
        """Get list of CSS token names."""
        return self.design.tokens

    @property
    def ui_components(self) -> list[str]:
        """Get list of allowed UI component names."""
        return self.design.ui_exports

    @property
    def checklist(self) -> list[ChecklistRule]:
        """Get checklist rules."""
        return self.design.checklist


class DesignCatalogDesign(BaseModel, extra="ignore", populate_by_name=True):
    """Design section of the catalog."""

    checklist: list[ChecklistRule] = Field(default_factory=list)
    tokens: list[str] = Field(default_factory=list)
    ui_exports: list[str] = Field(default_factory=list, alias="uiExports")


def load_design_catalog(catalog_path: str) -> DesignCatalog:
    """Load and validate the design catalog from a JSON file.

    Args:
        catalog_path: Path to catalog.json.

    Returns:
        Validated DesignCatalog instance.

    Raises:
        ValueError: If catalog is invalid or has unstable IDs.
    """
    import json

    with open(catalog_path, encoding="utf-8") as f:
        data = json.load(f)

    catalog = DesignCatalog.model_validate(data)

    # Verify checklist IDs are stable (alphanumeric with hyphens/underscores)
    for rule in catalog.design.checklist:
        if not rule.id.replace("-", "").replace("_", "").isalnum():
            raise ValueError(f"Invalid checklist rule ID: {rule.id}")

    return catalog
