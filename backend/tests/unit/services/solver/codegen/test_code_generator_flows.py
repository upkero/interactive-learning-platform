"""Tests for the edge cases of the CodeGenerator loop."""

from __future__ import annotations

import json

import pytest

from src.app.contracts.codegen.issue import CodegenFeedback, CodegenIssue
from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.core.settings.codegen import CodegenSettings
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.schemas import (
    DesignCatalog,
    GeneratedWidget,
    JudgeIssue,
    JudgeVerdict,
)
from tests.support.fakes.codegen import (
    FakeJudge,
    create_decision_log,
    create_sample_catalog,
    create_sample_request,
    create_settings,
    create_valid_widget,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.fakes.sandbox.sandbox import FakeSandbox

pytestmark = pytest.mark.unit


class TestCodeGeneratorEdgeCases:
    """Edge case tests for CodeGenerator."""

    @pytest.fixture
    def catalog(self) -> DesignCatalog:
        return create_sample_catalog()

    @pytest.fixture
    def sample_request(self) -> CodegenRequest:
        return create_sample_request()

    @pytest.fixture
    def settings(self) -> CodegenSettings:
        return create_settings()

    @pytest.fixture
    def metrics(self) -> RecordingMetricsCollector:
        return RecordingMetricsCollector()

    @pytest.fixture
    def decisions(self, metrics: RecordingMetricsCollector) -> DecisionLog:
        return create_decision_log(metrics)

    @pytest.fixture
    def fake_llm(self) -> FakeLLMClient:
        return FakeLLMClient()

    @pytest.fixture
    def fake_sandbox(self) -> FakeSandbox:
        return FakeSandbox()

    @pytest.fixture
    def fake_judge(self) -> FakeJudge:
        return FakeJudge()

    @pytest.fixture
    def generator(
        self,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        catalog: DesignCatalog,
        settings: CodegenSettings,
        decisions: DecisionLog,
    ) -> CodeGenerator:
        return CodeGenerator(
            llm=fake_llm,
            sandbox=fake_sandbox,
            judge=fake_judge,
            catalog=catalog,
            settings=settings,
            decisions=decisions,
        )

    @pytest.mark.asyncio
    async def test_preflight_size_limit_rejects(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
        metrics: RecordingMetricsCollector,
    ) -> None:
        """Test: source exceeding max bytes -> SIZE issue, attempt counted."""
        large_tsx = "export default function Widget() { return <div>" + "x" * 30000 + "</div>; }"
        bad_widget = GeneratedWidget(
            source_tsx=large_tsx,
            params_schema_json=json.dumps({"type": "object"}),
            usage_params_json=json.dumps({}),
            extra_param_sets_json=json.dumps([]),
            labels_json=json.dumps({}),
        )
        # Provide 3 widgets for 3 attempts (all will be rejected by preflight)
        fake_llm._structured = [bad_widget, bad_widget, bad_widget]

        result = await generator.generate(sample_request)

        assert result is None
        assert len(fake_llm.requests) == 3  # All 3 attempts call LLM
        assert fake_sandbox.request_count == 0

        verdicts = metrics.counters_named("judge.verdicts")
        assert len(verdicts) == 3
        for v in verdicts:
            assert v.labels["accepted"] == "false"
            assert v.labels["attempt"] in ("1", "2", "3")

    @pytest.mark.asyncio
    async def test_judge_verdict_converts_to_codegen_issues(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: judge issues are converted to CodegenFeedback for next attempt."""
        widget1 = create_valid_widget()
        widget2 = GeneratedWidget(
            source_tsx=widget1.source_tsx.replace("Test", "Fixed"),
            params_schema_json=widget1.params_schema_json,
            usage_params_json=widget1.usage_params_json,
            extra_param_sets_json=widget1.extra_param_sets_json,
            labels_json=widget1.labels_json,
        )
        fake_llm._structured = [widget1, widget2]

        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js="compiled",
                console_errors=(),
                screenshots_png_base64=("light-1", "light-2", "dark-1"),
                timings={"total_ms": 50.0},
            )
        )
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js="compiled",
                console_errors=(),
                screenshots_png_base64=("light-1", "light-2", "dark-1"),
                timings={"total_ms": 50.0},
            )
        )

        fake_judge.queue_verdict(
            JudgeVerdict(
                accept=False,
                issues=[
                    JudgeIssue(
                        check_id="DS-03",
                        severity="major",
                        message="Hardcoded text found",
                        fix_hint="Move text to labels",
                    )
                ],
            )
        )
        fake_judge.queue_verdict(JudgeVerdict(accept=True, issues=[]))

        result = await generator.generate(sample_request)

        assert result is not None
        assert result.attempts == 2

        # Check that second request contains the DS-03 issue
        req2 = fake_llm.requests[1]
        msg2 = req2.messages[0].content
        assert "DS-03" in msg2
        assert "Hardcoded text" in msg2


class TestPreflightRuntimeIssues:
    """Tests for the _runtime_issues helper method."""

    def test_runtime_issues_from_ok_false(self) -> None:
        """Test that ok=False creates RUNTIME issue."""
        from src.app.services.solver.codegen.code_generator import CodeGenerator

        # We can't easily test private method, but we test through the full flow
        run = SandboxRunResult(
            ok=False,
            compiled_js=None,
            console_errors=("SyntaxError: unexpected token",),
            screenshots_png_base64=(),
            timings={},
        )

        gen = CodeGenerator.__new__(CodeGenerator)
        issues = gen._runtime_issues(run, expected_screenshots=3, declarative=False)

        assert len(issues) == 1
        assert issues[0].check_id == "RUNTIME"
        assert issues[0].severity == "blocker"
        assert "SyntaxError" in issues[0].message
        assert "Fix the TypeScript errors" in issues[0].fix_hint

    def test_runtime_issues_from_console_errors(self) -> None:
        """Test that console errors create RUNTIME issue even when ok=True."""
        run = SandboxRunResult(
            ok=True,
            compiled_js="compiled",
            console_errors=("ReferenceError: x undefined", "TypeError: y not a function"),
            screenshots_png_base64=("img",),
            timings={},
        )

        gen = CodeGenerator.__new__(CodeGenerator)
        issues = gen._runtime_issues(run, expected_screenshots=3, declarative=False)

        assert len(issues) == 1
        assert issues[0].check_id == "RUNTIME"
        assert "ReferenceError" in issues[0].message
        assert "TypeError" in issues[0].message

    def test_no_runtime_issues_when_clean(self) -> None:
        """Test that clean run returns empty issues."""
        run = SandboxRunResult(
            ok=True,
            compiled_js="compiled",
            console_errors=(),
            screenshots_png_base64=("light-1", "light-2", "dark-1"),
            timings={},
        )

        gen = CodeGenerator.__new__(CodeGenerator)
        issues = gen._runtime_issues(run, expected_screenshots=3, declarative=False)

        assert len(issues) == 0


class TestDraftRequest:
    """Tests for the _draft_request helper."""

    @pytest.fixture
    def catalog(self) -> DesignCatalog:
        return create_sample_catalog()

    @pytest.fixture
    def settings(self) -> CodegenSettings:
        return create_settings()

    @pytest.fixture
    def generator(self, catalog: DesignCatalog, settings: CodegenSettings) -> CodeGenerator:
        gen = CodeGenerator.__new__(CodeGenerator)
        gen._catalog = catalog
        gen._settings = settings
        return gen

    def test_draft_request_structure(self, generator: CodeGenerator) -> None:
        """Test that draft request has correct structure."""
        request = create_sample_request()
        llm_req = generator._draft_request(request, None)

        assert llm_req.purpose == "codegen"
        assert len(llm_req.system) == 1
        assert llm_req.system[0].cache is True
        assert llm_req.max_tokens == 8192
        assert llm_req.temperature == 0.2
        assert llm_req.metadata["part_id"] == request.part_id
        assert len(llm_req.messages) == 1
        assert llm_req.messages[0].role == "user"

    def test_draft_request_with_feedback(self, generator: CodeGenerator) -> None:
        """Test that draft request includes feedback when provided."""
        request = create_sample_request()
        feedback = CodegenFeedback(
            attempt=1,
            previous_source="old code",
            issues=(
                CodegenIssue(
                    check_id="DS-01",
                    severity="blocker",
                    message="Bad color",
                    fix_hint="Fix it",
                ),
            ),
        )
        llm_req = generator._draft_request(request, feedback)

        assert len(llm_req.messages) == 1
        content = llm_req.messages[0].content
        assert "<previous_attempt" in content
        assert "DS-01" in content
        assert "Bad color" in content
