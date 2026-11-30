"""Concurrent directive resolution for the processing pipeline (story 2.7.1)."""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass

from src.app.contracts.pipeline import quiz_key
from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetFallback, WidgetOutcome
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.ports import (
    QuizGenerationRequest,
    QuizGeneratorPort,
    WidgetResolveRequest,
    WidgetResolverPort,
)
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective, MainPassResult
from src.app.core.settings.pipeline import PipelineSettings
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
) -> DirectiveResolutionResult:
    """
    Resolve widget and quiz directives concurrently with a shared deadline.

    Uses asyncio.TaskGroup for structured concurrency, with asyncio.timeout_at
    for the shared deadline and a semaphore for max concurrency.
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

    semaphore = asyncio.Semaphore(settings.max_concurrency)

    widgets: dict[str, WidgetOutcome] = {}
    quizzes: dict[str, QuizOutcome] = {}

    async def resolve_widget(directive: MainPassDirective) -> None:
        async with semaphore:
            try:
                async with asyncio.timeout_at(deadline):
                    outcome = await widget_resolver.resolve(
                        WidgetResolveRequest(
                            part_id=context.part_id,
                            directive=directive,
                            position=directive_positions.get(directive.ref, 0),
                            image_ids=image_ids,
                            locale=context.locale,
                        )
                    )
                widgets[directive.ref] = outcome
            except TimeoutError:
                # Timeout -> pending with fallback
                widgets[directive.ref] = WidgetOutcome.pending(
                    directive=directive,
                    title=directive.intent[:100],
                    fallback=WidgetFallback(
                        kind="text",
                        text=render_stage_message(context.locale, "widget_timeout", {}),
                    ),
                )
            except Exception:
                # Other error -> fallback
                logger.exception("widget.resolve_failed", extra={"ref": directive.ref})
                widgets[directive.ref] = WidgetOutcome.fallback_widget(
                    directive=directive,
                    title=directive.intent[:100],
                    fallback=WidgetFallback(
                        kind="text",
                        text=render_stage_message(context.locale, "widget_error", {}),
                    ),
                )

    async def generate_quiz(directive: MainPassDirective) -> None:
        async with semaphore:
            try:
                async with asyncio.timeout_at(deadline):
                    # Build real QuizGenerationContext with actual data from PartContext
                    quiz_context = QuizGenerationContext(
                        source_fragment=directive.source_span,
                        profile=context.reader_profile,
                        quiz_key=quiz_keys[directive.ref],
                        key_terms=main_pass_result.draft.key_terms,
                        document_id=context.document_id,
                        part_id=context.part_id,
                    )
                    request = QuizGenerationRequest(
                        part_id=context.part_id,
                        directive=directive,
                        quiz_key=quiz_keys[directive.ref],
                        quiz_index=quiz_indexes[directive.ref],
                        context=quiz_context,
                    )
                    outcome = await quiz_generator.generate(request)
                quizzes[directive.ref] = outcome
            except TimeoutError:
                # Timeout -> dropped
                logger.warning("quiz.timeout", extra={"ref": directive.ref})
                quizzes[directive.ref] = QuizOutcome.dropped(directive_ref=directive.ref, key=quiz_keys[directive.ref])
            except Exception:
                # Other error -> dropped
                logger.exception("quiz.generate_failed", extra={"ref": directive.ref})
                quizzes[directive.ref] = QuizOutcome.dropped(directive_ref=directive.ref, key=quiz_keys[directive.ref])

    # Use TaskGroup for structured concurrency with shared deadline
    async with asyncio.TaskGroup() as tg:
        for directive in widget_directives:
            tg.create_task(resolve_widget(directive))
        for directive in quiz_directives:
            tg.create_task(generate_quiz(directive))

    return DirectiveResolutionResult(widgets=widgets, quizzes=quizzes)


__all__ = ["DirectiveResolutionResult", "resolve_directives"]
