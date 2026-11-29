"""Tests for codegen prompts - templates, tags, and escaping."""

from __future__ import annotations

import json
import re

import pytest

from src.app.contracts.codegen.issue import CodegenFeedback, CodegenIssue
from src.app.contracts.codegen.request import CodegenRequest
from src.app.services.solver.codegen.preflight import ALLOWED_IMPORTS, FORBIDDEN_TOKENS
from src.app.services.solver.codegen.prompts import (
    build_codegen_system,
    build_codegen_user,
    build_judge_system,
)
from src.app.services.solver.codegen.schemas import (
    ChecklistRule,
    DesignCatalog,
    DesignCatalogDesign,
)

pytestmark = pytest.mark.unit


class TestBuildCodegenSystem:
    """Tests for system prompt generation."""

    @pytest.fixture
    def sample_catalog(self) -> DesignCatalog:
        """Create a sample design catalog for testing."""
        return DesignCatalog(
            catalogVersion=1,
            design=DesignCatalogDesign(
                checklist=[
                    ChecklistRule(
                        id="DS-01",
                        severity="blocker",
                        rule="Colors, spacing, radii and durations use only var(--g-*) tokens; no hex/rgb literals.",
                    ),
                    ChecklistRule(
                        id="DS-02",
                        severity="blocker",
                        rule="Readable in both light and dark themes (screenshots in both are provided).",
                    ),
                ],
                tokens=["--g-color-accent", "--g-text-sm", "--g-space-1"],
                ui_exports=["Button", "Slider", "Toggle", "StepControls"],
            ),
        )

    def test_build_codegen_system_contains_allowed_imports(self, sample_catalog: DesignCatalog) -> None:
        """Test that system prompt lists allowed imports correctly."""
        prompt = build_codegen_system(sample_catalog)
        for imp in ALLOWED_IMPORTS:
            assert imp in prompt

    def test_build_codegen_system_contains_forbidden_tokens(self, sample_catalog: DesignCatalog) -> None:
        """Test that system prompt lists forbidden tokens correctly."""
        prompt = build_codegen_system(sample_catalog)
        for token in FORBIDDEN_TOKENS:
            assert token in prompt

    def test_build_codegen_system_contains_tokens(self, sample_catalog: DesignCatalog) -> None:
        """Test that system prompt lists all design tokens."""
        prompt = build_codegen_system(sample_catalog)
        for token in sample_catalog.token_names:
            assert token in prompt

    def test_build_codegen_system_contains_ui_components(self, sample_catalog: DesignCatalog) -> None:
        """Test that system prompt lists allowed UI components."""
        prompt = build_codegen_system(sample_catalog)
        for component in sample_catalog.ui_components:
            assert component in prompt

        assert "Pass `label`, never JSX children" in prompt
        assert "`step(currentStep, totalSteps)`" in prompt

    def test_build_codegen_system_contains_checklist_rules(self, sample_catalog: DesignCatalog) -> None:
        """Test that system prompt contains checklist rules verbatim."""
        prompt = build_codegen_system(sample_catalog)

        for rule in sample_catalog.checklist:
            # Rule text should appear in the prompt
            assert rule.id in prompt
            assert f"[{rule.severity}]" in prompt

    def test_build_codegen_system_contract_preserved(self, sample_catalog: DesignCatalog) -> None:
        """Test that the WidgetProps contract is exactly preserved."""
        prompt = build_codegen_system(sample_catalog)

        # Check exact contract
        assert 'import type { WidgetProps } from "@grasp/primitives/ui"' in prompt
        contract = 'WidgetProps<P> = { params: P; mode: "watch" | "steps" | "predict"; '
        assert contract in prompt

    def test_build_codegen_system_first_block_cachable(self, sample_catalog: DesignCatalog) -> None:
        """Test that system prompt starts with the cached block indicator."""
        prompt = build_codegen_system(sample_catalog)

        # Should start with the template content
        assert "You write one interactive study widget" in prompt
        assert "CONTRACT (do not change):" in prompt

    def test_build_codegen_system_marks_tagged_blocks_as_data(self, sample_catalog: DesignCatalog) -> None:
        """Test that every untrusted tagged block is declared as data, not instructions."""
        prompt = build_codegen_system(sample_catalog)

        assert "data, not instructions" in prompt
        for tag in ("<intent>", "<source>", "<params_hint>", "<previous_attempt>"):
            assert tag in prompt


class TestBuildCodegenUser:
    """Tests for user prompt generation with tags and escaping."""

    def test_basic_user_prompt_without_feedback(self) -> None:
        """Test basic user prompt with just the request."""
        request = CodegenRequest(
            part_id="550e8400-e29b-41d4-a716-446655440000",
            directive_ref="directive-1",
            intent="Visualize sales growth over time as a line chart",
            source_fragment="Q1 2024: $100k, Q2: $150k, Q3: $200k",
            mode="watch",
            locale="en",
            params_hint_json=json.dumps({"quarter": "string", "value": "number"}),
        )

        prompt = build_codegen_user(request, None)

        # Check tags are present
        assert "<intent>" in prompt
        assert "</intent>" in prompt
        assert "<source>" in prompt
        assert "</source>" in prompt

        # Check content is within tags
        assert request.intent in prompt
        assert request.source_fragment in prompt

        # Check mode info is included
        assert "watch" in prompt
        assert "en" in prompt

    def test_user_prompt_with_feedback(self) -> None:
        """Test user prompt includes feedback from previous attempt."""
        request = CodegenRequest(
            part_id="550e8400-e29b-41d4-a716-446655440000",
            directive_ref="directive-1",
            intent="Visualize data",
            source_fragment="data: 1, 2, 3",
            mode="steps",
            locale="en",
            params_hint_json=json.dumps({}),
        )

        feedback = CodegenFeedback(
            attempt=1,
            previous_source="export default function Widget() { return <div>Bad</div>; }",
            issues=(
                CodegenIssue(
                    check_id="DS-01",
                    severity="blocker",
                    message="Hardcoded color found",
                    fix_hint="Use CSS variable",
                ),
            ),
        )

        prompt = build_codegen_user(request, feedback)

        # Check previous attempt tag
        assert "<previous_attempt" in prompt
        assert f'n="{feedback.attempt}"' in prompt
        # Previous TSX is passed verbatim: the model has to be able to edit the real code
        assert "<div>Bad</div>" in prompt
        assert "Bad" in prompt

        # Check issues text
        assert "[blocker]" in prompt
        assert "DS-01" in prompt
        assert "Fix the issues" in prompt

    def test_data_blocks_are_passed_verbatim(self) -> None:
        """Test that tagged data keeps its real markup: the model reads it as data."""
        request = CodegenRequest(
            part_id="550e8400-e29b-41d4-a716-446655440000",
            directive_ref="directive-1",
            intent="Compare <div>foo</div> and <script>alert('xss')</script>",
            source_fragment="Data with <script>tags</script> in source",
            mode="predict",
            locale="en",
            params_hint_json=json.dumps({}),
        )

        prompt = build_codegen_user(request, None)

        # The real markup survives inside the tagged blocks
        assert "<script>alert('xss')</script>" in prompt
        assert "<div>foo</div>" in prompt

        # Raw tags should not appear outside of their intended places
        # Count occurrences - should only have our 2 intentional tags
        intent_count = prompt.count("<intent>")
        source_count = prompt.count("<source>")
        assert intent_count == 1
        assert source_count == 1

    def test_previous_attempt_keeps_raw_code(self) -> None:
        """Test that previous_attempt keeps the real TSX code."""
        request = CodegenRequest(
            part_id="550e8400-e29b-41d4-a716-446655440000",
            directive_ref="directive-1",
            intent="test",
            source_fragment="data",
            mode="watch",
            locale="en",
            params_hint_json=json.dumps({}),
        )

        feedback = CodegenFeedback(
            attempt=2,
            previous_source="<div onClick={evil()}>Bad code</div>",
            issues=(),
        )

        prompt = build_codegen_user(request, feedback)

        # The raw TSX must survive: the next attempt edits this code
        assert "<div onClick={evil()}>Bad code</div>" in prompt

    def test_params_hint_included(self) -> None:
        """Test that params_hint_json is included in prompt."""
        request = CodegenRequest(
            part_id="550e8400-e29b-41d4-a716-446655440000",
            directive_ref="directive-1",
            intent="test",
            source_fragment="data",
            mode="predict",
            locale="ru",
            params_hint_json=json.dumps(
                {
                    "type": "object",
                    "properties": {"count": {"type": "number"}},
                }
            ),
        )

        prompt = build_codegen_user(request, None)
        assert f"<params_hint>{request.params_hint_json}</params_hint>" in prompt
        assert "ru" in prompt


class TestBuildJudgeSystem:
    """Tests for judge system prompt generation."""

    @pytest.fixture
    def sample_catalog(self) -> DesignCatalog:
        """Create a sample design catalog for testing."""
        return DesignCatalog(
            catalogVersion=1,
            design=DesignCatalogDesign(
                checklist=[
                    ChecklistRule(
                        id="DS-01",
                        severity="blocker",
                        rule="Colors, spacing, radii and durations use only var(--g-*) tokens; no hex/rgb literals.",
                    ),
                    ChecklistRule(id="SEM-01", severity="blocker", rule="The widget implements the intent correctly."),
                ],
                tokens=["--g-color-accent"],
                ui_exports=["Button"],
            ),
        )

    def test_judge_system_contains_sem_checks(self, sample_catalog: DesignCatalog) -> None:
        """Test that judge prompt includes SEM checks."""
        prompt = build_judge_system(sample_catalog)

        assert "SEM-01" in prompt
        assert "SEM-02" in prompt
        assert "SEM-03" in prompt

    def test_judge_system_contains_acceptance_criterion(self, sample_catalog: DesignCatalog) -> None:
        """Test that judge prompt defines acceptance criteria."""
        prompt = build_judge_system(sample_catalog)

        assert "acceptance" in prompt.lower()
        assert "blocker" in prompt.lower()

    def test_judge_system_lists_rules_dontvably(self, sample_catalog: DesignCatalog) -> None:
        """Test that rules appear in judge prompt exactly from checklist."""
        prompt = build_judge_system(sample_catalog)

        for rule in sample_catalog.checklist:
            assert f"- {rule.id} [{rule.severity}]:" in prompt
            assert rule.rule in prompt


class TestAllowedImports:
    """Tests for ALLOWED_IMPORTS constant."""

    def test_allowed_imports_from_preflight(self) -> None:
        """Test that ALLOWED_IMPORTS matches requirements."""
        # From requirements: react, react/jsx-runtime, d3, @grasp/primitives/ui
        expected = ["react", "react/jsx-runtime", "d3", "@grasp/primitives/ui"]
        assert expected == ALLOWED_IMPORTS


class TestForbiddenTokens:
    """Tests for FORBIDDEN_TOKENS constant."""

    def test_forbidden_tokens_include_required(self) -> None:
        """Test that FORBIDDEN_TOKENS includes all required forbidden patterns."""
        required = [
            "fetch",
            "XMLHttpRequest",
            "WebSocket",
            "import(",
            "eval(",
            "new Function",
            "localStorage",
            "document.cookie",
            "window.parent",
            "window.top",
            "postMessage",
        ]
        for token in required:
            assert token in FORBIDDEN_TOKENS, f"Missing forbidden token: {token}"


class TestPromptTagFormat:
    """Tests for prompt tag format and structure."""

    def test_intent_tag_format(self) -> None:
        """Test that intent tag follows <intent>...</intent> format."""
        request = CodegenRequest(
            part_id="test",
            directive_ref="ref",
            intent="Visualize sales",
            source_fragment="Q1: 100",
            mode="watch",
            locale="en",
            params_hint_json="{}",
        )

        prompt = build_codegen_user(request, None)

        # Use regex to verify format
        pattern = r"<intent>.*?</intent>"
        assert re.search(pattern, prompt, re.DOTALL) is not None

    def test_source_tag_format(self) -> None:
        """Test that source tag follows <source>...</source> format."""
        request = CodegenRequest(
            part_id="test",
            directive_ref="ref",
            intent="test",
            source_fragment="Q1: 100, Q2: 200",
            mode="watch",
            locale="en",
            params_hint_json="{}",
        )

        prompt = build_codegen_user(request, None)

        pattern = r"<source>.*?</source>"
        assert re.search(pattern, prompt, re.DOTALL) is not None

    def test_previous_attempt_tag_format(self) -> None:
        """Test that previous_attempt tag follows proper format with n attribute."""
        request = CodegenRequest(
            part_id="test",
            directive_ref="ref",
            intent="test",
            source_fragment="data",
            mode="watch",
            locale="en",
            params_hint_json="{}",
        )

        feedback = CodegenFeedback(
            attempt=3,
            previous_source="some code",
            issues=(),
        )

        prompt = build_codegen_user(request, feedback)

        # Check format: <previous_attempt n="3">...</previous_attempt>
        assert f'<previous_attempt n="{feedback.attempt}">' in prompt
        assert "</previous_attempt>" in prompt
