"""End-to-end unit test of the 2.5 synthesis loop with the real Judge.

Unlike ``test_code_generator.py`` (which uses a scripted judge double), this
module wires the production :class:`Judge` into :class:`CodeGenerator` and
drives both the generator and the judge through one shared
:class:`FakeLLMClient` queue, exactly as the acceptance criterion of story 2.5
describes it.
"""

from __future__ import annotations

from typing import Literal

import pytest

from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.llm.image_part import ImagePart
from src.app.contracts.llm.text_part import TextPart
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.exceptions.llm import LLMOutputTruncatedError
from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.judge import Judge
from src.app.services.solver.codegen.schemas import (
    GeneratedWidget,
    JudgeIssue,
    JudgeVerdict,
)
from tests.support.fakes.codegen import (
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


def _variant(source: str) -> GeneratedWidget:
    """Build a widget whose TSX differs only in the rendered label."""
    widget = create_valid_widget()
    return GeneratedWidget(
        source_tsx=widget.source_tsx.replace("Test Chart", source),
        params_schema_json=widget.params_schema_json,
        usage_params_json=widget.usage_params_json,
        extra_param_sets_json=widget.extra_param_sets_json,
        labels_json=widget.labels_json,
    )


def _clean_run() -> SandboxRunResult:
    """Build a successful sandbox result without console errors."""
    return SandboxRunResult(
        ok=True,
        compiled_js="compiled js",
        console_errors=(),
        screenshots_png_base64=("light-1", "light-2", "dark-1"),
        timings={"total_ms": 12.0},
    )


def _broken_run() -> SandboxRunResult:
    """Build a sandbox result that reports a console error."""
    return SandboxRunResult(
        ok=True,
        compiled_js="compiled js",
        console_errors=("ReferenceError: x is not defined",),
        screenshots_png_base64=("light-1", "light-2", "dark-1"),
        timings={"total_ms": 12.0},
    )


class TestCodegenEndToEnd:
    """Story 2.5 acceptance flow: console error -> judge reject -> accept."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("source", ["", " \n\t"])
    async def test_empty_source_is_retried_before_sandbox(self, source: str) -> None:
        draft = create_valid_widget()
        empty_draft = GeneratedWidget.model_validate({**draft.model_dump(), "source_tsx": source})
        llm = FakeLLMClient(structured=[empty_draft, draft, JudgeVerdict(accept=True)])
        sandbox = FakeSandbox([_clean_run()])
        catalog = create_sample_catalog()
        generator = CodeGenerator(
            llm=llm,
            sandbox=sandbox,
            judge=Judge(llm=llm, catalog=catalog),
            catalog=catalog,
            settings=create_settings(),
            decisions=create_decision_log(RecordingMetricsCollector()),
        )

        result = await generator.generate(create_sample_request())

        assert result is not None and result.attempts == 2
        assert [request.purpose for request in llm.requests] == ["codegen", "codegen", "judge"]
        assert "EMPTY_SOURCE" in llm.requests[1].messages[0].content
        assert [request.source_tsx for request in sandbox.requests] == [draft.source_tsx]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("stage", ["codegen", "judge"])
    async def test_truncated_response_uses_one_attempt_and_recovers(
        self, stage: Literal["codegen", "judge"], caplog: pytest.LogCaptureFixture
    ) -> None:
        draft = create_valid_widget()
        truncated = LLMOutputTruncatedError("incomplete JSON")
        queue: list[GeneratedWidget | JudgeVerdict | LLMOutputTruncatedError] = (
            [truncated, draft] if stage == "codegen" else [draft, truncated]
        )
        queue.append(JudgeVerdict(accept=True))
        llm = FakeLLMClient(structured=queue)
        sandbox = FakeSandbox()
        sandbox.queue_result(_clean_run())
        catalog = create_sample_catalog()
        metrics = RecordingMetricsCollector()
        generator = CodeGenerator(
            llm=llm,
            sandbox=sandbox,
            judge=Judge(llm=llm, catalog=catalog),
            catalog=catalog,
            settings=create_settings(),
            decisions=create_decision_log(metrics),
        )

        with caplog.at_level("INFO"):
            result = await generator.generate(create_sample_request())

        assert result is not None and result.attempts == 2
        assert sandbox.request_count == 1
        rejection = next(record for record in caplog.records if record.message == "codegen.rejected")
        assert rejection.__dict__["stage"] == stage
        assert rejection.__dict__["attempt"] == 1
        assert rejection.__dict__["issues"] == ["OUTPUT_TRUNCATED"]
        assert [metric.labels["accepted"] for metric in metrics.counters_named("judge.verdicts")] == ["false", "true"]
        if stage == "codegen":
            assert [request.purpose for request in llm.requests] == ["codegen", "codegen", "judge"]
            assert "OUTPUT_TRUNCATED" in llm.requests[1].messages[0].content
        else:
            assert [request.purpose for request in llm.requests] == ["codegen", "judge", "judge"]
            assert llm.requests[1].messages[0].content == llm.requests[2].messages[0].content
        judge_content = llm.requests[-1].messages[0].content
        assert isinstance(judge_content, tuple) and isinstance(judge_content[0], TextPart)
        assert '<labels>{"title": "Test Chart"}</labels>' in judge_content[0].text

    @pytest.mark.asyncio
    @pytest.mark.parametrize("stage", ["codegen", "judge"])
    async def test_truncated_responses_respect_attempt_limit(self, stage: Literal["codegen", "judge"]) -> None:
        errors = [LLMOutputTruncatedError("incomplete JSON") for _ in range(3)]
        llm = FakeLLMClient(structured=errors if stage == "codegen" else [create_valid_widget(), *errors])
        sandbox = FakeSandbox()
        if stage == "judge":
            sandbox.queue_result(_clean_run())
        catalog = create_sample_catalog()
        metrics = RecordingMetricsCollector()
        generator = CodeGenerator(
            llm=llm,
            sandbox=sandbox,
            judge=Judge(llm=llm, catalog=catalog),
            catalog=catalog,
            settings=create_settings(),
            decisions=create_decision_log(metrics),
        )

        assert await generator.generate(create_sample_request()) is None
        assert sandbox.request_count == (0 if stage == "codegen" else 1)
        assert [call.purpose for call in llm.requests].count(stage) == 3
        assert len(metrics.counters_named("judge.verdicts")) == 3

    @pytest.mark.asyncio
    async def test_console_error_then_judge_reject_then_accept(self) -> None:
        """The loop retries three times and accepts the third draft."""
        metrics = RecordingMetricsCollector()
        llm = FakeLLMClient(
            structured=[
                _variant("First draft"),
                _variant("Second draft"),
                JudgeVerdict(
                    accept=False,
                    issues=[
                        JudgeIssue(
                            check_id="DS-01",
                            severity="major",
                            message="Hardcoded color instead of a token",
                            fix_hint="Use the design token",
                        )
                    ],
                ),
                _variant("Third draft"),
                JudgeVerdict(accept=True, issues=[]),
            ]
        )
        sandbox = FakeSandbox()
        sandbox.queue_result(_broken_run())
        sandbox.queue_result(_clean_run())
        sandbox.queue_result(_clean_run())

        catalog = create_sample_catalog()
        generator = CodeGenerator(
            llm=llm,
            sandbox=sandbox,
            judge=Judge(llm=llm, catalog=catalog),
            catalog=catalog,
            settings=create_settings(),
            decisions=create_decision_log(metrics),
        )

        result = await generator.generate(create_sample_request())

        assert result is not None
        assert result.attempts == 3
        assert result.verdict.accepted is True
        assert result.compiled_js == "compiled js"

        # 3 generator calls + 2 judge calls share one queue.
        assert len(llm.requests) == 5
        purposes = [request.purpose for request in llm.requests]
        assert purposes == ["codegen", "codegen", "judge", "codegen", "judge"]

        # The second and third generation prompts carry the previous attempt.
        second_prompt = llm.requests[1].messages[0].content
        assert "<previous_attempt" in second_prompt
        assert "RUNTIME" in second_prompt
        assert "ReferenceError" in second_prompt

        third_prompt = llm.requests[3].messages[0].content
        assert "<previous_attempt" in third_prompt
        assert "DS-01" in third_prompt
        assert "Hardcoded color" in third_prompt

        # The judge saw the screenshots of the accepted attempt.
        judge_content = llm.requests[4].messages[0].content
        assert isinstance(judge_content, tuple)
        assert isinstance(judge_content[0], TextPart)
        assert "#1" in judge_content[0].text
        images = [part for part in judge_content if isinstance(part, ImagePart)]
        assert [image.data_base64 for image in images] == ["light-1", "light-2", "dark-1"]

        # Every attempt is recorded in the decision log.
        counter_labels = [labels for name, labels, _ in metrics.labeled_counters if name == "judge.verdicts"]
        assert counter_labels == [
            {"accepted": "false", "attempt": "1"},
            {"accepted": "false", "attempt": "2"},
            {"accepted": "true", "attempt": "3"},
        ]

    @pytest.mark.asyncio
    async def test_judge_is_not_called_when_sandbox_reports_errors(self) -> None:
        """A console error keeps the judge out of the loop."""
        metrics = RecordingMetricsCollector()
        llm = FakeLLMClient(structured=[_variant("Only draft") for _ in range(3)])
        sandbox = FakeSandbox()
        for _ in range(3):
            sandbox.queue_result(_broken_run())

        catalog = create_sample_catalog()
        generator = CodeGenerator(
            llm=llm,
            sandbox=sandbox,
            judge=Judge(llm=llm, catalog=catalog),
            catalog=catalog,
            settings=create_settings(),
            decisions=create_decision_log(metrics),
        )

        result = await generator.generate(create_sample_request())

        assert result is None
        # Only the three generator calls happened - the judge was never reached.
        assert [request.purpose for request in llm.requests] == ["codegen"] * 3
        assert sandbox.request_count == 3


def test_request_fixture_shape() -> None:
    """Guard the shared request factory against accidental changes."""
    request: CodegenRequest = create_sample_request()
    assert request.part_id
    assert request.directive_ref


@pytest.mark.parametrize(
    ("compiled_js", "screenshots", "message"),
    [
        (None, ("light-1", "light-2", "dark-1"), "compiled JavaScript"),
        (" ", ("light-1", "light-2", "dark-1"), "compiled JavaScript"),
        ("compiled js", (), "3 non-empty screenshots"),
        ("compiled js", ("light-1", "light-2"), "3 non-empty screenshots"),
        ("compiled js", ("light-1", "light-2", ""), "3 non-empty screenshots"),
    ],
)
async def test_incomplete_success_does_not_reach_the_judge(
    compiled_js: str | None, screenshots: tuple[str, ...], message: str
) -> None:
    llm = FakeLLMClient(structured=[_variant("First draft"), _variant("Fixed draft"), JudgeVerdict(accept=True)])
    sandbox = FakeSandbox()
    sandbox.queue_result(SandboxRunResult(ok=True, compiled_js=compiled_js, screenshots_png_base64=screenshots))
    sandbox.queue_result(_clean_run())
    catalog = create_sample_catalog()
    generator = CodeGenerator(
        llm=llm,
        sandbox=sandbox,
        judge=Judge(llm=llm, catalog=catalog),
        catalog=catalog,
        settings=create_settings(),
        decisions=create_decision_log(RecordingMetricsCollector()),
    )

    result = await generator.generate(create_sample_request())

    assert result is not None
    assert result.attempts == 2
    assert [request.purpose for request in llm.requests] == ["codegen", "codegen", "judge"]
    assert message in llm.requests[1].messages[0].content
