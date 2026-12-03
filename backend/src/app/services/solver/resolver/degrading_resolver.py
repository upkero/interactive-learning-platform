"""DegradingResolver: a failed stage does not fail the part (story 2.4).

The resolver catches the error of a stage, writes a ``Degradation`` into the
trail of the current call and continues with the next branch of the
algorithm. ``CancelledError`` is not caught: the timeout of the pipeline
(story 2.7) must reach the caller.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from src.app.contracts.solver.degradation import Degradation
from src.app.services.solver.resolver.resolver import ResolutionTrace, Resolver

logger = logging.getLogger(__name__)

T = TypeVar("T")


class DegradingResolver(Resolver):
    """Resolver that catches the errors of the stages and degrades."""

    async def _stage(
        self,
        trace: ResolutionTrace,
        stage: str,
        fallback: str,
        *,
        default: T,
        action: Callable[[], Awaitable[T]],
    ) -> T:
        try:
            return await action()
        except Exception as exc:  # CancelledError is a BaseException and is not caught
            logger.warning(
                "Resolver stage %s failed, falling back to %s.",
                stage,
                fallback,
                exc_info=True,
            )
            trace.degradations.append(Degradation(stage=stage, reason=type(exc).__name__, fallback=fallback))
            return default


__all__ = ["DegradingResolver"]
