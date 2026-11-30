"""Unit tests of the concurrent directive resolution (story 2.7.1)."""

import asyncio
import hashlib
from uuid import uuid4

import pytest

from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetOutcome
from src.app.contracts.pipeline.requests import WidgetResolveRequest
from src.app.core.settings.pipeline import PipelineSettings
from src.app.services.solver.pipeline.directive_resolver import resolve_directives
from tests.support.fixtures.pipeline import (
    FakeQuizGenerator,
    FakeWidgetResolver,
    build_context,
    build_main_pass_result,
    quiz_directive,
    ready_widget,
    widget_directive,
)

pytestmark = pytest.mark.unit


def _deadline(seconds: float = 5.0) -> float:
    return asyncio.get_running_loop().time() + seconds


def _settings(max_concurrency: int = 4) -> PipelineSettings:
    return PipelineSettings(widget_deadline_seconds=255, max_concurrency=max_concurrency)


async def test_widget_timeout_becomes_pending_and_keeps_the_other_widget() -> None:
    context = build_context()
    slow = widget_directive("w1")
    fast = widget_directive("w2")
    result = build_main_pass_result([slow, fast])
    resolver = FakeWidgetResolver(
        {"w1": ready_widget(slow), "w2": ready_widget(fast)},
        delays={"w1": 5.0},
    )

    resolution = await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=resolver,
        quiz_generator=FakeQuizGenerator(),
        settings=_settings(),
        deadline=_deadline(0.05),
    )

    assert resolution.widgets["w1"].status == "pending"
    assert resolution.widgets["w1"].fallback is not None
    assert resolution.widgets["w2"].status == "ready"


async def test_widget_error_becomes_fallback_only_for_that_widget() -> None:
    context = build_context()
    broken = widget_directive("w1")
    alive = widget_directive("w2")
    result = build_main_pass_result([broken, alive])
    resolver = FakeWidgetResolver(
        {"w1": ready_widget(broken), "w2": ready_widget(alive)},
        errors=["w1"],
    )

    resolution = await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=resolver,
        quiz_generator=FakeQuizGenerator(),
        settings=_settings(),
        deadline=_deadline(),
    )

    assert resolution.widgets["w1"].status == "fallback"
    assert resolution.widgets["w2"].status == "ready"


async def test_quiz_timeout_becomes_dropped() -> None:
    context = build_context()
    slow = quiz_directive("q1")
    result = build_main_pass_result([slow])
    generator = FakeQuizGenerator(
        {"q1": QuizOutcome.ready(directive_ref="q1", public={}, answer={})},
        delays={"q1": 5.0},
    )

    resolution = await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=FakeWidgetResolver(),
        quiz_generator=generator,
        settings=_settings(),
        deadline=_deadline(0.05),
    )

    assert resolution.quizzes["q1"].status == "dropped"


async def test_quiz_error_becomes_dropped() -> None:
    context = build_context()
    broken = quiz_directive("q1")
    result = build_main_pass_result([broken])
    generator = FakeQuizGenerator(errors=["q1"])

    resolution = await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=FakeWidgetResolver(),
        quiz_generator=generator,
        settings=_settings(),
        deadline=_deadline(),
    )

    assert resolution.quizzes["q1"].status == "dropped"


async def test_quiz_keys_are_stable_and_a_dropped_quiz_does_not_shift_them() -> None:
    context = build_context()
    first = quiz_directive("q1")
    second = quiz_directive("q2")
    result = build_main_pass_result([first, second])
    generator = FakeQuizGenerator(
        {
            "q2": QuizOutcome.ready(directive_ref="q2", public={"type": "single_choice"}, answer={}),
        },
        errors=["q1"],
    )

    resolution = await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=FakeWidgetResolver(),
        quiz_generator=generator,
        settings=_settings(),
        deadline=_deadline(),
    )

    expected = hashlib.sha1(f"{context.part_id}1".encode()).hexdigest()[:12]
    assert resolution.quizzes["q2"].status == "ready"
    request = next(item for item in generator.requests if item.directive.ref == "q2")
    assert request.quiz_key == expected
    assert request.quiz_index == 1
    assert request.context.quiz_key == expected


async def test_quiz_request_carries_the_real_part_context() -> None:
    context = build_context()
    directive = quiz_directive("q1")
    result = build_main_pass_result([directive], key_terms=("SYN", "ACK"))
    generator = FakeQuizGenerator(
        {"q1": QuizOutcome.ready(directive_ref="q1", public={}, answer={})},
    )

    await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=FakeWidgetResolver(),
        quiz_generator=generator,
        settings=_settings(),
        deadline=_deadline(),
    )

    request = generator.requests[0]
    assert request.context.profile == context.reader_profile
    assert request.context.key_terms == ("SYN", "ACK")
    assert request.context.document_id == context.document_id
    assert request.context.part_id == context.part_id
    assert request.context.source_fragment == directive.source_span


async def test_directives_run_concurrently_but_the_semaphore_caps_them() -> None:
    context = build_context()
    directives = [widget_directive(f"w{index}") for index in range(3)]
    result = build_main_pass_result(directives)
    resolver = FakeWidgetResolver(
        {directive.ref: ready_widget(directive) for directive in directives},
        delays={directive.ref: 0.05 for directive in directives},
    )

    await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=resolver,
        quiz_generator=FakeQuizGenerator(),
        settings=_settings(max_concurrency=1),
        deadline=_deadline(),
    )

    assert resolver.max_active == 1


async def test_directives_queued_at_the_deadline_do_not_call_the_resolver_or_generator() -> None:
    slow = widget_directive("slow")
    queued = widget_directive("queued")
    quiz = quiz_directive("quiz")
    resolver = FakeWidgetResolver(
        {directive.ref: ready_widget(directive) for directive in (slow, queued)},
        delays={slow.ref: 5.0},
    )
    generator = FakeQuizGenerator({quiz.ref: QuizOutcome.ready(directive_ref=quiz.ref, public={}, answer={})})

    resolution = await resolve_directives(
        context=build_context(),
        main_pass_result=build_main_pass_result([slow, queued, quiz]),
        widget_resolver=resolver,
        quiz_generator=generator,
        settings=_settings(max_concurrency=1),
        deadline=_deadline(0.05),
    )

    assert [request.directive.ref for request in resolver.requests] == [slow.ref]
    assert not generator.requests
    assert resolution.widgets[slow.ref].status == "pending"
    assert resolution.widgets[queued.ref].status == "pending"
    assert resolution.quizzes[quiz.ref].status == "dropped"


async def test_cancellation_is_not_turned_into_a_placeholder_outcome() -> None:
    """A cancelled directive must not be published as pending or fallback."""
    context = build_context()
    directive = widget_directive("w1")
    result = build_main_pass_result([directive])

    class CancellingResolver(FakeWidgetResolver):
        async def resolve(self, request: WidgetResolveRequest) -> WidgetOutcome:
            raise asyncio.CancelledError

    resolution = await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=CancellingResolver(),
        quiz_generator=FakeQuizGenerator(),
        settings=_settings(),
        deadline=_deadline(),
    )

    assert "w1" not in resolution.widgets


async def test_resolution_without_directives_is_empty() -> None:
    context = build_context(part_id=uuid4())
    result = build_main_pass_result([])

    resolution = await resolve_directives(
        context=context,
        main_pass_result=result,
        widget_resolver=FakeWidgetResolver(),
        quiz_generator=FakeQuizGenerator(),
        settings=_settings(),
        deadline=_deadline(),
    )

    assert resolution.widgets == {}
    assert resolution.quizzes == {}
