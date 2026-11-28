"""Tests for the Judge component - evaluation of generated widgets."""

from __future__ import annotations

import json

import pytest

from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.llm.image_part import ImagePart
from src.app.contracts.llm.text_part import TextPart
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.services.solver.codegen.judge import Judge
from src.app.services.solver.codegen.prompts import build_judge_system
from src.app.services.solver.codegen.schemas import (
    DEFAULT_DESIGN_CATALOG_PATH,
    GeneratedWidget,
    JudgeIssue,
    JudgeVerdict,
    load_design_catalog,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient


class TestJudge:
    """Tests for the Judge class."""

    @pytest.fixture
    def sample_request(self) -> CodegenRequest:
        """Create a sample codegen request."""
        return CodegenRequest(
            part_id="550e8400-e29b-41d4-a716-446655440000",
            directive_ref="directive-1",
            intent="Visualize sales growth as a line chart",
            source_fragment="Q1: 100, Q2: 150, Q3: 200",
            mode="watch",
            locale="en",
            params_hint_json=json.dumps({"quarters": "array", "values": "array"}),
        )

    @pytest.fixture
    def sample_draft(self) -> GeneratedWidget:
        """Create a sample generated widget."""
        return GeneratedWidget(
            source_tsx=(
                "export default function Widget({ params, mode, labels }: "
                "WidgetProps<Params>) { return <div>Chart</div>; }"
            ),
            params_schema_json=json.dumps({"type": "object", "properties": {}}),
            usage_params_json=json.dumps({"data": [1, 2, 3]}),
            extra_param_sets_json=json.dumps([{"data": [4, 5, 6]}]),
            labels_json=json.dumps({"title": "Sales Growth"}),
        )

    @pytest.fixture
    def sample_run_result(self) -> SandboxRunResult:
        """Create a sample sandbox run result with screenshots."""
        return SandboxRunResult(
            ok=True,
            compiled_js="compiled code",
            console_errors=(),
            screenshots_png_base64=(
                "base64_light_1",
                "base64_light_2",
                "base64_dark_1",
            ),
            timings={"total_ms": 1234.5},
        )

    @pytest.fixture
    def system_prompt(self) -> str:
        """Load the judge system prompt from the actual catalog."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        return build_judge_system(catalog)

    @pytest.mark.asyncio
    async def test_judge_returns_verdict_from_fake_llm(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that Judge returns the verdict from the fake LLM."""
        # Prepare a scripted verdict
        expected_verdict = JudgeVerdict(
            accept=True,
            issues=[],
        )

        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        verdict = await judge.evaluate(sample_request, sample_draft, sample_run_result)

        assert verdict is expected_verdict
        assert verdict.accepted is True

    @pytest.mark.asyncio
    async def test_judge_request_has_correct_purpose(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the LLM request has purpose='judge'."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        assert len(fake_llm.requests) == 1
        request = fake_llm.requests[0]
        assert request.purpose == "judge"

    @pytest.mark.asyncio
    async def test_judge_request_has_max_tokens_2048(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the LLM request has max_tokens=2048."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        assert request.max_tokens == 2048

    @pytest.mark.asyncio
    async def test_judge_request_has_metadata_part_id(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the LLM request metadata includes part_id."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        assert request.metadata.get("part_id") == sample_request.part_id

    @pytest.mark.asyncio
    async def test_judge_request_has_single_system_block_with_cache(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the LLM request has exactly one system block with cache=True."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        assert len(request.system) == 1
        assert request.system[0].cache is True
        assert request.system[0].text == system_prompt

    @pytest.mark.asyncio
    async def test_judge_request_has_correct_number_of_images(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the number of ImageParts matches the number of screenshots."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        image_parts = [part for part in content if isinstance(part, ImagePart)]
        assert len(image_parts) == len(sample_run_result.screenshots_png_base64)

    @pytest.mark.asyncio
    async def test_judge_request_images_have_correct_media_type(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that all ImageParts have media_type='image/png'."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        for part in content:
            if isinstance(part, ImagePart):
                assert part.media_type == "image/png"

    @pytest.mark.asyncio
    async def test_judge_request_images_match_screenshots(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that ImagePart data_base64 matches the screenshot data in order."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        image_parts = [part for part in content if isinstance(part, ImagePart)]
        for i, (image_part, screenshot) in enumerate(
            zip(image_parts, sample_run_result.screenshots_png_base64, strict=False)
        ):
            assert image_part.data_base64 == screenshot, f"Screenshot #{i + 1} mismatch"

    @pytest.mark.asyncio
    async def test_judge_request_text_contains_intent(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the text part contains the intent."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        text_parts = [part for part in content if isinstance(part, TextPart)]
        assert len(text_parts) == 1
        text = text_parts[0].text
        assert f"<intent>{sample_request.intent}</intent>" in text

    @pytest.mark.asyncio
    async def test_judge_request_text_contains_source(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the text part contains the source fragment."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        text_parts = [part for part in content if isinstance(part, TextPart)]
        text = text_parts[0].text
        assert f"<source>{sample_request.source_fragment}</source>" in text

    @pytest.mark.asyncio
    async def test_judge_request_text_contains_tsx_code(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the text part contains the TSX source code."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        text_parts = [part for part in content if isinstance(part, TextPart)]
        text = text_parts[0].text
        assert "<code>" in text
        assert "</code>" in text
        assert sample_draft.source_tsx in text

    @pytest.mark.asyncio
    async def test_judge_request_text_contains_screenshot_numbers(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the text part references screenshot numbers (#1, #2, etc.)."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        text_parts = [part for part in content if isinstance(part, TextPart)]
        text = text_parts[0].text
        # Should mention screenshot numbers
        assert "#1" in text
        assert f"#{len(sample_run_result.screenshots_png_base64)}" in text

    @pytest.mark.asyncio
    async def test_judge_request_text_contains_parameter_sets(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that the text part lists parameter sets."""
        expected_verdict = JudgeVerdict(accept=True, issues=[])
        fake_llm = FakeLLMClient(structured=[expected_verdict])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        await judge.evaluate(sample_request, sample_draft, sample_run_result)

        request = fake_llm.requests[0]
        user_message = request.messages[0]
        content = user_message.content
        assert isinstance(content, tuple)

        text_parts = [part for part in content if isinstance(part, TextPart)]
        text = text_parts[0].text
        # Should contain parameter sets
        assert "Parameter set #1" in text
        assert "Parameter set #2" in text

    @pytest.mark.asyncio
    async def test_accepted_false_when_accept_true_but_major_issue(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that accepted is False when accept=True but there's a major issue."""
        verdict_with_major = JudgeVerdict(
            accept=True,
            issues=[JudgeIssue(check_id="DS-04", severity="major", message="Wrong component", fix_hint="Use Button")],
        )
        fake_llm = FakeLLMClient(structured=[verdict_with_major])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        verdict = await judge.evaluate(sample_request, sample_draft, sample_run_result)

        assert verdict.accept is True
        assert verdict.accepted is False

    @pytest.mark.asyncio
    async def test_accepted_false_when_accept_true_but_blocker_issue(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that accepted is False when accept=True but there's a blocker issue."""
        verdict_with_blocker = JudgeVerdict(
            accept=True,
            issues=[JudgeIssue(check_id="DS-01", severity="blocker", message="Hardcoded color", fix_hint="Use var")],
        )
        fake_llm = FakeLLMClient(structured=[verdict_with_blocker])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        verdict = await judge.evaluate(sample_request, sample_draft, sample_run_result)

        assert verdict.accept is True
        assert verdict.accepted is False

    @pytest.mark.asyncio
    async def test_accepted_true_when_accept_true_with_minor_issues(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that accepted is True when accept=True with only minor issues."""
        verdict_with_minor = JudgeVerdict(
            accept=True,
            issues=[
                JudgeIssue(
                    check_id="DS-08",
                    severity="minor",
                    message="Animation duration",
                    fix_hint="Use var(--g-duration-base)",
                ),
            ],
        )
        fake_llm = FakeLLMClient(structured=[verdict_with_minor])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        verdict = await judge.evaluate(sample_request, sample_draft, sample_run_result)

        assert verdict.accept is True
        assert verdict.accepted is True

    @pytest.mark.asyncio
    async def test_accepted_false_when_accept_false(
        self,
        sample_request: CodegenRequest,
        sample_draft: GeneratedWidget,
        sample_run_result: SandboxRunResult,
        system_prompt: str,
    ) -> None:
        """Test that accepted is False when accept=False."""
        verdict_rejected = JudgeVerdict(accept=False, issues=[])
        fake_llm = FakeLLMClient(structured=[verdict_rejected])
        judge = Judge(llm=fake_llm, system_prompt=system_prompt)

        verdict = await judge.evaluate(sample_request, sample_draft, sample_run_result)

        assert verdict.accept is False
        assert verdict.accepted is False


class TestJudgeSystemPrompt:
    """Tests for the judge system prompt content."""

    def test_system_prompt_contains_all_ds_rules(self) -> None:
        """Test that the system prompt contains all DS-01 through DS-10 rules."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        # Check all 10 DS rules are present
        for i in range(1, 11):
            rule_id = f"DS-{i:02d}"
            assert rule_id in system_prompt, f"Missing {rule_id} in system prompt"

    def test_system_prompt_contains_sem_rules(self) -> None:
        """Test that the system prompt contains SEM-01, SEM-02, SEM-03."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        assert "SEM-01" in system_prompt
        assert "SEM-02" in system_prompt
        assert "SEM-03" in system_prompt

    def test_system_prompt_contains_acceptance_criterion(self) -> None:
        """Test that the system prompt defines the acceptance criterion."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        assert "acceptance" in system_prompt.lower()
        assert "blocker" in system_prompt.lower()
        assert "major" in system_prompt.lower()

    def test_system_prompt_contains_screenshot_instructions(self) -> None:
        """Test that the system prompt has screenshot referencing instructions."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        assert "screenshot" in system_prompt.lower()
        assert "#1" in system_prompt or "number" in system_prompt.lower()

    def test_system_prompt_lists_rules_verbatim(self) -> None:
        """Test that checklist rules appear verbatim in the judge prompt."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        for rule in catalog.checklist:
            # The rule text should appear in the prompt
            assert rule.rule in system_prompt, f"Rule {rule.id} text not found verbatim"
            assert f"- {rule.id} [{rule.severity}]:" in system_prompt
