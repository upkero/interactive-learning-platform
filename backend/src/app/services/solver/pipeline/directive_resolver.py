"""Concurrent directive resolution for the processing pipeline (story 2.7.1)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from src.app.contracts.pipeline import quiz_key
from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetFallback, WidgetOutcome
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.requests import QuizGenerationRequest, WidgetResolveRequest
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective, MainPassResult
from src.app.core.settings.pipeline import PipelineSettings
from src.app.exceptions.llm import LLMError, LLMTimeoutError
from src.app.interfaces.services.pipeline_stages import QuizGeneratorPort, WidgetResolverPort
from src.app.services.progress.messages import render_stage_message

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class DirectiveResolutionResult:
    widgets: Mapping[str, WidgetOutcome]
    quizzes: Mapping[str, QuizOutcome]


async def resolve_directives(
    context: PartContext,
    main_pass_result: MainPassResult,
    widget_resolver: WidgetResolverPort,
    quiz_generator: QuizGeneratorPort,
    settings: PipelineSettings,
    deadline: float,
    *,
    on_widget_ready: Callable[[str, WidgetOutcome], Awaitable[None]] | None = None,
) -> DirectiveResolutionResult:
    """
    Resolve widget and quiz directives concurrently with a shared deadline.

    Uses asyncio.TaskGroup for structured concurrency, with asyncio.timeout_at
    for the shared deadline and a semaphore for max concurrency. Ready
    widgets are reported as they finish, outside the resolution semaphore.
    """
    widget_directives = [d for d in main_pass_result.draft.directives if d.kind == "widget"]
    quiz_directives = [d for d in main_pass_result.draft.directives if d.kind == "quiz"]

    # Compute quiz keys once based on position in Markdown (0-based among quiz directives)
    quiz_keys: dict[str, str] = {}
    quiz_indexes: dict[str, int] = {}
    for index, directive in enumerate(quiz_directives):
        quiz_keys[directive.ref] = quiz_key(context.part_id, index)
        quiz_indexes[directive.ref] = index

    # The resolver stores the position of the directive in the part and needs
    # the pictures of the part to decide whether it may fall back to them.
    directive_positions = {directive.ref: index for index, directive in enumerate(main_pass_result.draft.directives)}
    image_ids = {image.alias: image.id for image in context.images}

    loop = asyncio.get_running_loop()
    semaphore = asyncio.Semaphore(settings.max_concurrency)

    widgets: dict[str, WidgetOutcome] = {}
    quizzes: dict[str, QuizOutcome] = {}

    async def resolve_widget(directive: MainPassDirective) -> None:
        try:
            async with asyncio.timeout_at(deadline), semaphore:
                if loop.time() >= deadline:
                    raise TimeoutError
                outcome = await widget_resolver.resolve(
                    WidgetResolveRequest(
                        part_id=context.part_id,
                        directive=directive,
                        position=directive_positions[directive.ref],
                        image_ids=image_ids,
                        locale=context.locale,
                    )
                )
        except TimeoutError:
            outcome = WidgetOutcome.pending(
                directive=directive,
                title=directive.intent[:100],
                fallback=WidgetFallback(
                    kind="text",
                    text=render_stage_message(context.locale, "widget_timeout", {}),
                ),
            )
        except Exception:
            logger.exception("widget.resolve_failed", extra={"ref": directive.ref})
            outcome = WidgetOutcome.fallback_widget(
                directive=directive,
                title=directive.intent[:100],
                fallback=WidgetFallback(
                    kind="text",
                    text=render_stage_message(context.locale, "widget_error", {}),
                ),
            )

        widgets[directive.ref] = outcome
        if outcome.status == "ready" and on_widget_ready is not None:
            try:
                async with asyncio.timeout_at(deadline):
                    await on_widget_ready(directive.ref, outcome)
            except Exception:
                logger.warning("widget.ready_notification_failed", extra={"ref": directive.ref}, exc_info=True)

    async def generate_quiz(directive: MainPassDirective) -> None:
        key = quiz_keys[directive.ref]
        try:
            async with asyncio.timeout_at(deadline), semaphore:
                if loop.time() >= deadline:
                    raise TimeoutError
                quiz_context = QuizGenerationContext(
                    source_fragment=directive.source_span,
                    profile=context.reader_profile,
                    quiz_key=key,
                    key_terms=main_pass_result.draft.key_terms,
                    document_id=context.document_id,
                    part_id=context.part_id,
                )
                outcome = await quiz_generator.generate(
                    QuizGenerationRequest(
                        part_id=context.part_id,
                        directive=directive,
                        quiz_key=key,
                        quiz_index=quiz_indexes[directive.ref],
                        context=quiz_context,
                    )
                )
        except (TimeoutError, LLMTimeoutError):
            logger.warning("quiz.timeout", extra={"ref": directive.ref})
            outcome = QuizOutcome.dropped(directive_ref=directive.ref, key=key, reason="timeout")
        except Exception as exc:
            logger.exception("quiz.generate_failed", extra={"ref": directive.ref})
            reason = "provider_error" if isinstance(exc, LLMError) else "generation_error"
            outcome = QuizOutcome.dropped(directive_ref=directive.ref, key=key, reason=reason)
        quizzes[directive.ref] = outcome

    # Use TaskGroup for structured concurrency with shared deadline
    async with asyncio.TaskGroup() as tg:
        for directive in widget_directives:
            tg.create_task(resolve_widget(directive))
        for directive in quiz_directives:
            tg.create_task(generate_quiz(directive))

    return DirectiveResolutionResult(widgets=widgets, quizzes=quizzes)


__all__ = ["DirectiveResolutionResult", "resolve_directives"]
