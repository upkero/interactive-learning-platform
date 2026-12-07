"""Tests for the CodeGenerator agentic loop.

Covers the generation -> preflight -> sandbox -> judge cycle with retries.
"""

from __future__ import annotations

import json

import pytest

from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.core.settings.codegen import CodegenSettings
from src.app.exceptions.sandbox import SandboxTimeoutError, SandboxUnavailableError
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.schemas import (
    DesignCatalog,
    GeneratedWidget,
    GeneratedWidgetProgram,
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


class TestCodeGeneratorBasic:
    """Basic tests for CodeGenerator."""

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
    async def test_accepted_on_first_attempt(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test successful generation on first attempt."""
        widget = create_valid_widget()
        fake_llm._structured = [widget]
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js="compiled js here",
                console_errors=(),
                screenshots_png_base64=("light-1", "light-2", "dark-1"),
                timings={"total_ms": 100.0},
            )
        )
        fake_judge.queue_verdict(JudgeVerdict(accept=True, issues=[]))

        result = await generator.generate(sample_request)

        assert result is not None
        assert result.attempts == 1
        assert result.verdict.accepted is True
        assert result.compiled_js == "compiled js here"
        assert len(fake_llm.requests) == 1
        assert fake_sandbox.request_count == 1

    @pytest.mark.asyncio
    async def test_declarative_result_keeps_program_separate_from_compiled_js(
        self,
        generator: CodeGenerator,
        settings: CodegenSettings,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        settings.widget_format = "grasp-json"
        program = {"version": 2, "frames": [{"nodes": [{"kind": "heading", "text": "Test"}]}]}
        fields = create_valid_widget().model_dump(exclude={"source_tsx"})
        fake_llm._structured = [GeneratedWidgetProgram(widget_program_json=json.dumps(program), **fields)]
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js=None,
                widget_program=program,
                screenshots_png_base64=("light-1", "light-2", "dark-1"),
            )
        )
        fake_judge.queue_verdict(JudgeVerdict(accept=True, issues=[]))

        result = await generator.generate(sample_request)

        assert result is not None
        assert result.widget_program == program
        assert result.compiled_js is None
        assert fake_sandbox.requests[0].widget_program == program
        assert fake_sandbox.requests[0].source_tsx is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("sandbox_ok", "console_errors", "extra_hint"),
        [
            (False, ("Invalid node kind",), "Widget program validation or rendering failed"),
            (True, ("Error resolving an input label",), "Console errors detected"),
            (True, (), "first frame also renders in the dark theme"),
        ],
    )
    async def test_declarative_retry_request_explains_how_to_fix_the_program(
        self,
        generator: CodeGenerator,
        settings: CodegenSettings,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
        sandbox_ok: bool,
        console_errors: tuple[str, ...],
        extra_hint: str,
    ) -> None:
        settings.widget_format = "grasp-json"
        program = {"version": 2, "frames": [{"nodes": [{"kind": "heading", "text": "Test"}]}]}
        fields = create_valid_widget().model_dump(exclude={"source_tsx"})
        widget = GeneratedWidgetProgram(widget_program_json=json.dumps(program), **fields)
        fake_llm._structured = [widget, widget]
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=sandbox_ok,
                widget_program=program if sandbox_ok else None,
                console_errors=console_errors,
                screenshots_png_base64=("light-1",) if sandbox_ok else (),
            )
        )
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                widget_program=program,
                screenshots_png_base64=("light-1", "light-2", "dark-1"),
            )
        )
        fake_judge.queue_verdict(JudgeVerdict(accept=True, issues=[]))

        result = await generator.generate(sample_request)

        assert result is not None
        assert result.attempts == 2
        assert len(fake_llm.requests) == 2
        retry = fake_llm.requests[1].messages[0].content
        assert widget.widget_program_json in retry
        assert "JSON v2 widget grammar" in retry
        assert "input parameter and label references" in retry
        assert "first frame renders for every supplied parameter set" in retry
        assert extra_hint in retry
        assert "TypeScript" not in retry
        assert "component" not in retry

    @pytest.mark.asyncio
    async def test_console_error_first_then_accept_on_third(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: console error on 1st -> judge rejects on 2nd -> accept on 3rd."""
        widget1 = create_valid_widget()
        widget2 = GeneratedWidget(
            source_tsx=widget1.source_tsx.replace("Test", "Test2"),
            params_schema_json=widget1.params_schema_json,
            usage_params_json=widget1.usage_params_json,
            extra_param_sets_json=widget1.extra_param_sets_json,
            labels_json=widget1.labels_json,
        )
        widget3 = GeneratedWidget(
            source_tsx=widget1.source_tsx.replace("Test", "Test3"),
            params_schema_json=widget1.params_schema_json,
            usage_params_json=widget1.usage_params_json,
            extra_param_sets_json=widget1.extra_param_sets_json,
            labels_json=widget1.labels_json,
        )

        fake_llm._structured = [widget1, widget2, widget3]

        # 1st attempt: console error
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js="compiled",
                console_errors=("ReferenceError: x is not defined",),
                screenshots_png_base64=("img",),
                timings={"total_ms": 50.0},
            )
        )
        # 2nd attempt: clean sandbox but judge rejects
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
                        check_id="DS-01",
                        severity="blocker",
                        message="Hardcoded color",
                        fix_hint="Use CSS variable",
                    )
                ],
            )
        )
        # 3rd attempt: clean sandbox, judge accepts
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js="compiled",
                console_errors=(),
                screenshots_png_base64=("light-1", "light-2", "dark-1"),
                timings={"total_ms": 50.0},
            )
        )
        fake_judge.queue_verdict(JudgeVerdict(accept=True, issues=[]))

        result = await generator.generate(sample_request)

        assert result is not None
        assert result.attempts == 3
        assert result.verdict.accepted is True

        # Check that 2nd and 3rd requests contain previous attempt and issues
        assert len(fake_llm.requests) == 3
        req2 = fake_llm.requests[1]
        req3 = fake_llm.requests[2]

        # Second request should have previous_attempt and RUNTIME issue
        msg2 = req2.messages[0].content
        assert "<previous_attempt" in msg2
        assert "RUNTIME" in msg2
        assert "ReferenceError" in msg2

        # Third request should have previous_attempt and DS-01 issue
        msg3 = req3.messages[0].content
        assert "<previous_attempt" in msg3
        assert "DS-01" in msg3
        assert "Hardcoded color" in msg3

    @pytest.mark.asyncio
    async def test_three_rejections_returns_none(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
        metrics: RecordingMetricsCollector,
    ) -> None:
        """Test: three rejections in a row -> returns None."""
        widgets = [
            GeneratedWidget(
                source_tsx=f"""
import React from "react";
export default function Widget() {{ return <div>Attempt {i}</div>; }}
""",
                params_schema_json=json.dumps({"type": "object"}),
                usage_params_json=json.dumps({}),
                extra_param_sets_json=json.dumps([]),
                labels_json=json.dumps({}),
            )
            for i in range(1, 4)
        ]
        fake_llm._structured = widgets  # type: ignore[assignment]

        # All three have console errors
        for _ in range(3):
            fake_sandbox.queue_result(
                SandboxRunResult(
                    ok=True,
                    compiled_js="compiled",
                    console_errors=("Error: something failed",),
                    screenshots_png_base64=("img",),
                    timings={"total_ms": 50.0},
                )
            )

        result = await generator.generate(sample_request)

        assert result is None
        assert len(fake_llm.requests) == 3
        assert fake_sandbox.request_count == 3

        # Check decision log has 3 verdicts with accepted=false
        verdicts = metrics.counters_named("judge.verdicts")
        assert len(verdicts) == 3
        for v in verdicts:
            assert v.labels["accepted"] == "false"
            assert v.labels["attempt"] in ("1", "2", "3")

    @pytest.mark.asyncio
    async def test_preflight_rejects_fetch_no_sandbox_call(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
        metrics: RecordingMetricsCollector,
    ) -> None:
        """Test: TSX with fetch -> preflight rejects, sandbox not called, judge not called."""
        bad_widget = GeneratedWidget(
            source_tsx="""
import React from "react";
export default async function Widget() {
    const data = await fetch("/api/data");
    return <div>{data}</div>;
}
""",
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
        assert fake_sandbox.request_count == 0  # Sandbox never called
        # Judge should not be called (no verdicts from judge)
        # But DecisionLog still records the rejection for each attempt
        verdicts = metrics.counters_named("judge.verdicts")
        assert len(verdicts) == 3
        for v in verdicts:
            assert v.labels["accepted"] == "false"
            assert v.labels["attempt"] in ("1", "2", "3")
        # Issues are logged but not included in metrics labels
        # The test verifies the correct number of verdicts are recorded

    @pytest.mark.asyncio
    @pytest.mark.parametrize("module", ["lodash", "@grasp/primitives/ui/Button"])
    async def test_preflight_rejects_unsupported_import(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        module: str,
        sample_request: CodegenRequest,
    ) -> None:
        """Unsupported imports never reach the sandbox or the judge."""
        bad_widget = GeneratedWidget(
            source_tsx=f"""
import React from "react";
import item from "{module}";
export default function Widget() {{ return <div>Test</div>; }}
""",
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

    @pytest.mark.asyncio
    async def test_sandbox_unavailable_error_propagates(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: SandboxUnavailableError -> propagates immediately, no retry."""
        widget = create_valid_widget()
        fake_llm._structured = [widget]
        fake_sandbox.queue_exception(SandboxUnavailableError("connection refused"))

        with pytest.raises(SandboxUnavailableError):
            await generator.generate(sample_request)

        assert len(fake_llm.requests) == 1
        assert fake_sandbox.request_count == 1

    @pytest.mark.asyncio
    async def test_sandbox_timeout_error_propagates(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: SandboxTimeoutError -> propagates immediately, no retry."""
        widget = create_valid_widget()
        fake_llm._structured = [widget]
        fake_sandbox.queue_exception(SandboxTimeoutError("execution timed out"))

        with pytest.raises(SandboxTimeoutError):
            await generator.generate(sample_request)

        assert len(fake_llm.requests) == 1
        assert fake_sandbox.request_count == 1

    @pytest.mark.asyncio
    async def test_run_ok_false_creates_runtime_issue_no_judge(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
        metrics: RecordingMetricsCollector,
    ) -> None:
        """Test: run.ok=False -> RUNTIME issue, judge not called, decision logged."""
        widget = create_valid_widget()
        fake_llm._structured = [widget, widget, widget]
        # Queue 3 sandbox results (one per attempt)
        for _ in range(3):
            fake_sandbox.queue_result(
                SandboxRunResult(
                    ok=False,
                    compiled_js=None,
                    console_errors=("SyntaxError: unexpected token",),
                    screenshots_png_base64=(),
                    timings={"total_ms": 10.0},
                )
            )

        result = await generator.generate(sample_request)

        assert result is None
        assert len(fake_llm.requests) == 3  # All 3 attempts call LLM
        assert fake_sandbox.request_count == 3
        # Judge should not be called for runtime failures
        # But decision log should record the rejection for each attempt
        verdicts = metrics.counters_named("judge.verdicts")
        assert len(verdicts) == 3
        for v in verdicts:
            assert v.labels["accepted"] == "false"
            assert v.labels["attempt"] in ("1", "2", "3")

    @pytest.mark.asyncio
    async def test_judge_not_called_when_preflight_fails(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: judge evaluate() is never called when preflight rejects."""
        # Queue a verdict in fake_judge to detect if it's called
        fake_judge.queue_verdict(JudgeVerdict(accept=True, issues=[]))

        bad_widget = GeneratedWidget(
            source_tsx="""
import React from "react";
import axios from "axios";
export default function Widget() { return <div>Test</div>; }
""",
            params_schema_json=json.dumps({"type": "object"}),
            usage_params_json=json.dumps({}),
            extra_param_sets_json=json.dumps([]),
            labels_json=json.dumps({}),
        )
        # Provide 3 widgets for 3 attempts (all will be rejected by preflight)
        fake_llm._structured = [bad_widget, bad_widget, bad_widget]

        result = await generator.generate(sample_request)

        assert result is None
        # fake_judge should still have its verdict (not consumed)
        assert len(fake_judge._verdicts) == 1

    @pytest.mark.asyncio
    async def test_judge_not_called_when_sandbox_has_console_errors(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: judge evaluate() is never called when sandbox has console errors."""
        fake_judge.queue_verdict(JudgeVerdict(accept=True, issues=[]))

        widget = create_valid_widget()
        fake_llm._structured = [widget, widget, widget]
        # Queue 3 sandbox results with console errors (one per attempt)
        for _ in range(3):
            fake_sandbox.queue_result(
                SandboxRunResult(
                    ok=True,
                    compiled_js="compiled",
                    console_errors=("TypeError: cannot read property",),
                    screenshots_png_base64=("img",),
                    timings={"total_ms": 50.0},
                )
            )

        result = await generator.generate(sample_request)

        assert result is None
        # fake_judge should still have its verdict (not consumed)
        assert len(fake_judge._verdicts) == 1
