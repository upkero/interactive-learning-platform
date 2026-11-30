"""Writing of the widget_usages rows from a widget outcome.

Stories 2.7.1 (publish) and 2.7.4 (finish the pending widgets) store the
same rows, so the mapping from an outcome to the stored usage lives here.
"""

from typing import Any
from uuid import UUID

from src.app.contracts.pipeline.outcomes import WidgetOutcome
from src.app.contracts.widgets import UsageStatus
from src.app.interfaces.repositories.widgets import WidgetUsageRepositoryProtocol

ATTEMPTS_KEY = "attempts"


async def write_usage(
    usages_repo: WidgetUsageRepositoryProtocol,
    part_id: UUID,
    directive_ref: str,
    outcome: WidgetOutcome,
    position: int,
    *,
    attempts: int = 0,
) -> None:
    """Upsert the usage row that mirrors one widget slot.

    A ready widget stores its own params; a pending one keeps the serialized
    directive and the fallback so the retry can rebuild it; a fallback stores
    only the replacement shown to the reader. ``attempts`` counts how often
    the pending slot was retried (story 2.7.4).
    """
    if outcome.status == "ready":
        await usages_repo.upsert(
            part_id=part_id,
            directive_ref=directive_ref,
            widget_id=outcome.widget_id,
            params=dict(outcome.params) if outcome.params else None,
            position=position,
            status=UsageStatus.READY,
        )
        return
    if outcome.status == "pending":
        params: dict[str, Any] = {
            "directive": outcome.directive_payload(),
            "fallback": outcome.fallback.to_content() if outcome.fallback else None,
        }
        if attempts:
            params[ATTEMPTS_KEY] = attempts
        await usages_repo.upsert(
            part_id=part_id,
            directive_ref=directive_ref,
            widget_id=None,
            params=params,
            position=position,
            status=UsageStatus.PENDING,
        )
        return
    await usages_repo.upsert(
        part_id=part_id,
        directive_ref=directive_ref,
        widget_id=None,
        params=outcome.fallback.to_content() if outcome.fallback else None,
        position=position,
        status=UsageStatus.FALLBACK,
    )


__all__ = ["ATTEMPTS_KEY", "write_usage"]
