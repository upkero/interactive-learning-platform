"""Tests for CodeGenerator agentic loop.

Tests the full generation → sandbox → evaluation cycle with retries.
Uses FakeLLMClient, FakeSandbox, and RecordingMetricsCollector.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from src.app.contracts.codegen.issue import CodegenFeedback, CodegenIssue
from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.exceptions.sandbox import SandboxTimeoutError, SandboxUnavailableError
from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.schemas import (
    DEFAULT_DESIGN_CATALOG_PATH,
    DesignCatalog,
    GeneratedWidget,
    JudgeIssue,
    JudgeVerdict,
    load_design_catalog,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.fakes.sandbox.sandbox import FakeSandbox

if TYPE_CHECKING:
    from src.app.core.settings.codegen import CodegenSettings
    from src.app.observability.decision_log import DecisionLog


class FakeJudge:
    """Test double for JudgeEvaluator protocol.

    Queues verdicts to return on each evaluate() call.
    """

    def __init__(self) -> None:
        self._verdicts: list[JudgeVerdict | Exception] = []

    def queue_verdict(self, verdict: JudgeVerdict | Exception) -> None:
        """Add a verdict to the queue."""
        self._verdicts.append(verdict)

    async def evaluate(
        self,
        sample_request: CodegenRequest,
        draft: GeneratedWidget,
        run: SandboxRunResult,
    ) -> JudgeVerdict:
        if not self._verdicts:
            raise AssertionError("FakeJudge: no scripted verdicts left")
        item = self._verdicts.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _create_sample_catalog() -> DesignCatalog:
    """Create a sample design catalog for tests."""
    return load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)


def _create_sample_request() -> CodegenRequest:
    """Create a sample codegen request."""
    return CodegenRequest(
        part_id="550e8400-e29b-41d4-a716-446655440000",
        directive_ref="directive-1",
        intent="Visualize a simple bar chart",
        source_fragment="Category A: 10, Category B: 20, Category C: 15",
        mode="watch",
        locale="en",
        params_hint_json=json.dumps({"categories": "string", "values": "number"}),
    )


def _sample_request() -> CodegenRequest:
    """Create a sample codegen request (fixture-friendly name)."""
    return _create_sample_request()


def _create_valid_widget() -> GeneratedWidget:
    """Create a valid GeneratedWidget for testing."""
    return GeneratedWidget(
        source_tsx=(
            'import React from "react";\n'
            'import { Button } from "@grasp/primitives/ui";\n'
            "\n"
            "export default function Widget(\n"
            "    { params, mode, labels }:\n"
            '    { params: { categories: string; values: number }; mode: "watch"; labels: Record<string, string> }\n'
            ") {\n"
            '    return <div style={{ width: "100%", height: "300px" }}>'
            "<h1>{labels.title}</h1><Button onClick={() => {}}>Test</Button></div>;\n"
            "}"
        ),
        params_schema_json=json.dumps(
            {
                "type": "object",
                "properties": {"categories": {"type": "string"}, "values": {"type": "number"}},
            }
        ),
        usage_params_json=json.dumps({"categories": "A,B,C", "values": 10}),
        extra_param_sets_json=json.dumps([{"categories": "X,Y,Z", "values": 20}]),
        labels_json=json.dumps({"title": "Test Chart"}),
    )


def _create_settings() -> CodegenSettings:
    """Create CodegenSettings for testing."""
    from src.app.core.settings.codegen import CodegenSettings

    return CodegenSettings(max_attempts=3, max_source_bytes=20480)


def _create_decision_log(metrics: RecordingMetricsCollector) -> DecisionLog:
    """Create DecisionLog with recording metrics."""
    from src.app.observability.decision_log import DecisionLog

    return DecisionLog(metrics=metrics, logger=MagicMock())


class TestCodeGeneratorBasic:
    """Basic tests for CodeGenerator."""

    @pytest.fixture
    def catalog(self) -> DesignCatalog:
        return _create_sample_catalog()

    @pytest.fixture
    def sample_request(self) -> CodegenRequest:
        return _create_sample_request()

    @pytest.fixture
    def settings(self) -> CodegenSettings:
        return _create_settings()

    @pytest.fixture
    def metrics(self) -> RecordingMetricsCollector:
        return RecordingMetricsCollector()

    @pytest.fixture
    def decisions(self, metrics: RecordingMetricsCollector) -> DecisionLog:
        return _create_decision_log(metrics)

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
        widget = _create_valid_widget()
        fake_llm._structured = [widget]
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js="compiled js here",
                console_errors=(),
                screenshots_png_base64=("base64img",),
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
    async def test_console_error_first_then_accept_on_third(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: console error on 1st -> judge rejects on 2nd -> accept on 3rd."""
        widget1 = _create_valid_widget()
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
                screenshots_png_base64=("img",),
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
                screenshots_png_base64=("img",),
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
    async def test_preflight_rejects_lodash_import(
        self,
        generator: CodeGenerator,
        fake_llm: FakeLLMClient,
        fake_sandbox: FakeSandbox,
        fake_judge: FakeJudge,
        sample_request: CodegenRequest,
    ) -> None:
        """Test: TSX with lodash import -> preflight rejects, sandbox not called."""
        bad_widget = GeneratedWidget(
            source_tsx="""
import React from "react";
import { debounce } from "lodash";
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
        widget = _create_valid_widget()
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
        widget = _create_valid_widget()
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
        widget = _create_valid_widget()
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

        widget = _create_valid_widget()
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


class TestCodeGeneratorEdgeCases:
    """Edge case tests for CodeGenerator."""

    @pytest.fixture
    def catalog(self) -> DesignCatalog:
        return _create_sample_catalog()

    @pytest.fixture
    def sample_request(self) -> CodegenRequest:
        return _create_sample_request()

    @pytest.fixture
    def settings(self) -> CodegenSettings:
        return _create_settings()

    @pytest.fixture
    def metrics(self) -> RecordingMetricsCollector:
        return RecordingMetricsCollector()

    @pytest.fixture
    def decisions(self, metrics: RecordingMetricsCollector) -> DecisionLog:
        return _create_decision_log(metrics)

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
        widget1 = _create_valid_widget()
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
                screenshots_png_base64=("img",),
                timings={"total_ms": 50.0},
            )
        )
        fake_sandbox.queue_result(
            SandboxRunResult(
                ok=True,
                compiled_js="compiled",
                console_errors=(),
                screenshots_png_base64=("img",),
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
        issues = gen._runtime_issues(run)

        assert len(issues) == 1
        assert issues[0].check_id == "RUNTIME"
        assert issues[0].severity == "blocker"
        assert "SyntaxError" in issues[0].message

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
        issues = gen._runtime_issues(run)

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
            screenshots_png_base64=("img",),
            timings={},
        )

        gen = CodeGenerator.__new__(CodeGenerator)
        issues = gen._runtime_issues(run)

        assert len(issues) == 0


class TestDraftRequest:
    """Tests for the _draft_request helper."""

    @pytest.fixture
    def catalog(self) -> DesignCatalog:
        return _create_sample_catalog()

    @pytest.fixture
    def settings(self) -> CodegenSettings:
        return _create_settings()

    @pytest.fixture
    def generator(self, catalog: DesignCatalog, settings: CodegenSettings) -> CodeGenerator:
        gen = CodeGenerator.__new__(CodeGenerator)
        gen._catalog = catalog
        gen._settings = settings
        return gen

    def test_draft_request_structure(self, generator: CodeGenerator) -> None:
        """Test that draft request has correct structure."""
        request = _create_sample_request()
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
        request = _create_sample_request()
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


# Ensure pytestmark is set for unit tests
pytestmark = pytest.mark.unit
