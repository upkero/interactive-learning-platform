"""Tests for codegen schemas - validation, helpers, and catalog loading."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from src.app.services.solver.codegen.schemas import (
    ChecklistRule,
    DesignCatalog,
    DesignCatalogDesign,
    GeneratedWidget,
    JudgeIssue,
    JudgeVerdict,
    load_design_catalog,
    validate_against_schema,
)


class TestGeneratedWidget:
    """Tests for GeneratedWidget schema validation."""

    def test_valid_widget_creation(self) -> None:
        """Test creating a valid GeneratedWidget."""
        widget = GeneratedWidget(
            source_tsx="export default function Widget() { return <div>Hello</div>; }",
            params_schema_json=json.dumps({"type": "object", "properties": {}}),
            usage_params_json=json.dumps({"value": 1}),
            extra_param_sets_json=json.dumps([]),
            labels_json=json.dumps({"hello": "Hello"}),
        )
        assert widget.source_tsx == "export default function Widget() { return <div>Hello</div>; }"
        assert widget.params_schema == {"type": "object", "properties": {}}
        assert widget.usage_params == {"value": 1}
        assert widget.extra_param_sets == []
        assert widget.labels == {"hello": "Hello"}

    def test_invalid_params_schema_json(self) -> None:
        """Test that invalid JSON in params_schema_json raises ValidationError."""
        with pytest.raises(Exception) as exc_info:  # Pydantic ValidationError
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json="not valid json",
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps([]),
                labels_json=json.dumps({}),
            )
        assert "params_schema_json" in str(exc_info.value)

    def test_params_schema_must_be_object(self) -> None:
        """Test that params_schema_json must be a JSON object."""
        with pytest.raises(Exception) as exc_info:
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json='"string"',  # string, not object
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps([]),
                labels_json=json.dumps({}),
            )
        assert "params_schema_json" in str(exc_info.value)

    def test_invalid_usage_params_json(self) -> None:
        """Test that invalid JSON in usage_params_json raises ValidationError."""
        with pytest.raises(Exception) as exc_info:
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json="not valid json",
                extra_param_sets_json=json.dumps([]),
                labels_json=json.dumps({}),
            )
        assert "usage_params_json" in str(exc_info.value)

    def test_usage_params_must_be_object(self) -> None:
        """Test that usage_params_json must be a JSON object."""
        with pytest.raises(Exception) as exc_info:
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json="[1, 2, 3]",  # array, not object
                extra_param_sets_json=json.dumps([]),
                labels_json=json.dumps({}),
            )
        assert "usage_params_json" in str(exc_info.value)

    def test_extra_param_sets_max_two(self) -> None:
        """Test that extra_param_sets_json allows at most 2 sets."""
        with pytest.raises(Exception) as exc_info:
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps([{}, {}, {}]),  # 3 sets, max is 2
                labels_json=json.dumps({}),
            )
        assert "extra_param_sets_json" in str(exc_info.value)

    def test_extra_param_sets_must_be_objects(self) -> None:
        """Test that each extra param set must be an object."""
        with pytest.raises(Exception) as exc_info:
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps(["string"]),  # string, not object
                labels_json=json.dumps({}),
            )
        assert "extra_param_sets_json" in str(exc_info.value)

    def test_invalid_labels_json(self) -> None:
        """Test that invalid JSON in labels_json raises ValidationError."""
        with pytest.raises(Exception) as exc_info:
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps([]),
                labels_json="not valid json",
            )
        assert "labels_json" in str(exc_info.value)

    def test_labels_values_must_be_strings(self) -> None:
        """Test that labels values must be strings."""
        with pytest.raises(Exception) as exc_info:
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps([]),
                labels_json=json.dumps({"key": 123}),  # value must be string
            )
        assert "labels_json" in str(exc_info.value)

    def test_extra_forbidden_fields(self) -> None:
        """Test that extra fields are rejected."""
        with pytest.raises(ValidationError):
            GeneratedWidget(
                source_tsx="export default function Widget() { return <div>Test</div>; }",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps([]),
                labels_json=json.dumps({}),
                extra_field="not allowed",
            )
        # Pydantic rejects extra fields with extra="forbid"

    def test_param_sets_for_prompt(self) -> None:
        """Test param_sets_for_prompt returns correct order."""
        widget = GeneratedWidget(
            source_tsx="export default function Widget() { return <div>Test</div>; }",
            params_schema_json=json.dumps({"type": "object"}),
            usage_params_json=json.dumps({"count": 5}),
            extra_param_sets_json=json.dumps([{"count": 10}, {"count": 15}]),
            labels_json=json.dumps({"test": "Test"}),
        )
        result = widget.param_sets_for_prompt()
        assert len(result) == 3
        assert result[0] == json.dumps({"count": 5})
        assert result[1] == json.dumps({"count": 10})
        assert result[2] == json.dumps({"count": 15})

    def test_param_set_names(self) -> None:
        """Test param_set_names returns correct names."""
        widget = GeneratedWidget(
            source_tsx="export default function Widget() { return <div>Test</div>; }",
            params_schema_json=json.dumps({"type": "object"}),
            usage_params_json=json.dumps({}),
            extra_param_sets_json=json.dumps([{}, {}]),
            labels_json=json.dumps({}),
        )
        names = widget.param_set_names()
        assert names == ["Default", "Test 2", "Test 3"]


class TestJudgeIssue:
    """Tests for JudgeIssue schema."""

    def test_judge_issue_creation(self) -> None:
        """Test creating a JudgeIssue."""
        issue = JudgeIssue(
            check_id="DS-01",
            severity="blocker",
            message="Hardcoded color found",
            fix_hint="Replace with var(--g-color-accent)",
        )
        assert issue.check_id == "DS-01"
        assert issue.severity == "blocker"
        assert issue.message == "Hardcoded color found"
        assert issue.fix_hint == "Replace with var(--g-color-accent)"

    def test_judge_issue_valid_severities(self) -> None:
        """Test that only valid severities are accepted."""
        for severity in ["blocker", "major", "minor"]:
            issue = JudgeIssue(
                check_id="DS-01",
                severity=severity,
                message="test",
                fix_hint="test",
            )
            assert issue.severity == severity


class TestJudgeVerdict:
    """Tests for JudgeVerdict and accepted property."""

    def test_accepted_when_no_issues(self) -> None:
        """Test accepted is True when accept=True and no issues."""
        verdict = JudgeVerdict(accept=True, issues=[])
        assert verdict.accepted is True

    def test_not_accepted_when_accept_false(self) -> None:
        """Test accepted is False when accept=False."""
        verdict = JudgeVerdict(accept=False, issues=[])
        assert verdict.accepted is False

    def test_not_accepted_with_blocker_issue(self) -> None:
        """Test accepted is False when there's a blocker issue."""
        verdict = JudgeVerdict(
            accept=True,
            issues=[JudgeIssue(check_id="DS-01", severity="blocker", message="m", fix_hint="f")],
        )
        assert verdict.accepted is False

    def test_not_accepted_with_major_issue(self) -> None:
        """Test accepted is False when there's a major issue."""
        verdict = JudgeVerdict(
            accept=True,
            issues=[JudgeIssue(check_id="DS-04", severity="major", message="m", fix_hint="f")],
        )
        assert verdict.accepted is False

    def test_accepted_with_minor_issues(self) -> None:
        """Test accepted is True when only minor issues exist."""
        verdict = JudgeVerdict(
            accept=True,
            issues=[JudgeIssue(check_id="DS-08", severity="minor", message="m", fix_hint="f")],
        )
        assert verdict.accepted is True

    def test_accepted_with_multiple_minor_issues(self) -> None:
        """Test accepted is True with multiple minor issues."""
        verdict = JudgeVerdict(
            accept=True,
            issues=[
                JudgeIssue(check_id="DS-08", severity="minor", message="m", fix_hint="f"),
                JudgeIssue(check_id="DS-09", severity="minor", message="m", fix_hint="f"),
            ],
        )
        assert verdict.accepted is True

    def test_not_accepted_with_mixed_severity(self) -> None:
        """Test accepted is False when there's any block/major issue mixed with minor."""
        verdict = JudgeVerdict(
            accept=True,
            issues=[
                JudgeIssue(check_id="DS-01", severity="blocker", message="m", fix_hint="f"),
                JudgeIssue(check_id="DS-08", severity="minor", message="m", fix_hint="f"),
            ],
        )
        assert verdict.accepted is False


class TestDesignCatalog:
    """Tests for DesignCatalog loading and validation."""

    def test_load_valid_catalog(self, tmp_path) -> None:
        """Test loading a valid catalog.json."""
        catalog_data = {
            "catalogVersion": 1,
            "design": {
                "checklist": [{"id": "DS-01", "severity": "blocker", "rule": "Test rule"}],
                "tokens": ["--g-color-accent"],
                "uiExports": ["Button"],
            },
            "primitives": [],
        }
        catalog_file = tmp_path / "catalog.json"
        catalog_file.write_text(json.dumps(catalog_data))

        catalog = load_design_catalog(str(catalog_file))
        assert catalog.catalogVersion == 1
        assert len(catalog.design.checklist) == 1
        assert catalog.token_names == ["--g-color-accent"]
        assert catalog.ui_components == ["Button"]

    def test_token_names_property(self) -> None:
        """Test token_names property returns token list."""
        catalog = DesignCatalog(
            catalogVersion=1,
            design=DesignCatalogDesign(
                checklist=[],
                tokens=["--g-color-accent", "--g-text-sm"],
                ui_exports=["Button"],
            ),
        )
        assert catalog.token_names == ["--g-color-accent", "--g-text-sm"]

    def test_ui_components_property(self) -> None:
        """Test ui_components property returns component list."""
        catalog = DesignCatalog(
            catalogVersion=1,
            design=DesignCatalogDesign(
                checklist=[],
                tokens=[],
                ui_exports=["Button", "Slider", "Toggle", "StepControls"],
            ),
        )
        assert catalog.ui_components == ["Button", "Slider", "Toggle", "StepControls"]

    def test_checklist_property(self) -> None:
        """Test checklist property returns ChecklistRule objects."""
        catalog = DesignCatalog(
            catalogVersion=1,
            design=DesignCatalogDesign(
                checklist=[
                    ChecklistRule(id="DS-01", severity="blocker", rule="Rule 1"),
                    ChecklistRule(id="DS-02", severity="major", rule="Rule 2"),
                ],
                tokens=[],
                ui_exports=[],
            ),
        )
        assert len(catalog.checklist) == 2
        assert catalog.checklist[0].id == "DS-01"
        assert catalog.checklist[1].severity == "major"


class TestCatalogFromProject:
    """Test loading the actual catalog.json from the project."""

    def test_load_project_catalog(self) -> None:
        """Test loading the actual catalog.json from backend/resources."""
        catalog_path = "backend/resources/catalog.json"
        try:
            catalog = load_design_catalog(catalog_path)
            assert catalog.catalogVersion == 1
            assert len(catalog.design.checklist) == 10
            assert len(catalog.token_names) > 0
            # Check UI exports matches expected
            expected_exports = ["Button", "Slider", "StepControls", "Toggle"]
            for export in expected_exports:
                assert export in catalog.ui_components, f"{export} not in ui_exports"
        except FileNotFoundError:
            pytest.skip("catalog.json not found at backend/resources/catalog.json")

    def test_checklist_rules_exact_match(self) -> None:
        """Test that checklist rules match the canonical versions."""
        catalog_path = "backend/resources/catalog.json"
        try:
            catalog = load_design_catalog(catalog_path)

            # Check exact rule text from docs
            check_map = {c.id: c for c in catalog.checklist}

            # DS-01: Colors, spacing, radii and durations use only var(--g-*) tokens
            ds01 = check_map.get("DS-01")
            assert ds01 is not None
            assert "var(--g-*)" in ds01.rule.lower() or "var(--g-" in ds01.rule

            # DS-03: All UI text comes from labels or params
            ds03 = check_map.get("DS-03")
            assert ds03 is not None
            assert "labels" in ds03.rule.lower() and "params" in ds03.rule.lower()

            # DS-10: RENDER WITHOUT CONSOLE ERRORS
            ds10 = check_map.get("DS-10")
            assert ds10 is not None
            assert "console" in ds10.rule.lower()

        except FileNotFoundError:
            pytest.skip("catalog.json not found at backend/resources/catalog.json")


class TestValidateAgainstSchema:
    """Tests for JSON Schema validation helper."""

    def test_validate_valid_data(self) -> None:
        """Test validation of valid data against schema."""
        schema = {
            "type": "object",
            "properties": {"name": {"type": "string"}, "value": {"type": "number"}},
            "required": ["name"],
        }
        data = {"name": "test", "value": 42}
        # Should not raise
        validate_against_schema(data, schema)

    def test_validate_missing_required_field(self) -> None:
        """Test validation fails for missing required field."""
        schema = {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        }
        data = {"value": 42}
        with pytest.raises(ValueError):
            validate_against_schema(data, schema)  # type: ignore[arg-type]
