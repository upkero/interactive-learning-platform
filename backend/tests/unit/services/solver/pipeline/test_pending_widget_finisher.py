"""Unit tests of the pending-widget finisher (story 2.7.4)."""

from dataclasses import replace
from typing import cast
from uuid import uuid4

import pytest
from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.pipeline.page_content import PageContent
from src.app.contracts.quota import LedgerOp
from src.app.contracts.widgets import UsageStatus
from src.app.core.settings.pipeline import PipelineSettings
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.pending_widgets import PendingWidgetFinisher
from tests.support.fakes.repositories.widgets import FakeWidgetUsageRepository
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fixtures.pipeline import (
    FakeContextLoader,
    FakeWidgetResolver,
    build_context,
    pending_widget,
    ready_widget,
    widget_directive,
)
from tests.support.fixtures.solver import RecoveryFixture, build_recovery

pytestmark = pytest.mark.unit


class _Harness:
    def __init__(
        self,
        finisher: PendingWidgetFinisher,
        case: RecoveryFixture,
        usages: FakeWidgetUsageRepository,
        notifier: FakeProgressNotifier,
        resolver: FakeWidgetResolver,
    ) -> None:
        self.finisher = finisher
        self.case = case
        self.usages = usages
        self.notifier = notifier
        self.resolver = resolver


def _slot(content: dict[str, JsonValue], ref: str) -> dict[str, JsonValue]:
    """The stored slot of one widget."""
    widgets = content.get("widgets")
    assert isinstance(widgets, dict)
    slot = widgets.get(ref)
    assert isinstance(slot, dict)
    return slot


def _content() -> PageContent:
    return PageContent(
        title="Установление TCP-соединения",
        markdown="## Тройное рукопожатие",
        widgets={
            "w1": {"status": "ready", "kind": "config", "widget_id": "x", "title": "Готово"},
            "w2": {
                "status": "pending",
                "title": "Виджет не готов",
                "fallback": {"type": "text", "text": "Виджет не готов"},
            },
        },
    )


async def _publish_with_pending(case: RecoveryFixture) -> FakeWidgetUsageRepository:
    """Publish a part whose only widget stayed pending."""
    usages = FakeWidgetUsageRepository()
    publisher = PartPublisher(
        session_factory=cast(async_sessionmaker[AsyncSession], lambda: case.session),
        parts_factory=lambda _: case.parts,
        usages_factory=lambda _: usages,
        ledger=case.quota,
        documents_factory=lambda _: case.documents,
        outbox=lambda _: case.outbox,
    )
    case.parts.store_record(replace(case.part, status=PartStatus.ASSEMBLING))
    await publisher.publish(
        build_context(part_id=case.part.id, document_id=case.document.id),
        _content(),
        {"w2": pending_widget(widget_directive("w2"))},
        {"w2": 1},
    )
    return usages


def _finisher(
    case: RecoveryFixture,
    usages: FakeWidgetUsageRepository,
    resolver: FakeWidgetResolver,
    notifier: FakeProgressNotifier,
    settings: PipelineSettings,
    generation_start_index: int,
) -> PendingWidgetFinisher:
    return PendingWidgetFinisher(
        session_factory=cast(async_sessionmaker[AsyncSession], lambda: case.session),
        parts_factory=lambda _: case.parts,
        usages_factory=lambda _: usages,
        context_loader=FakeContextLoader(
            replace(
                build_context(part_id=case.part.id, document_id=case.document.id),
                part_number=case.part.index - generation_start_index + 1,
            )
        ),
        widget_resolver=resolver,
        notifier=notifier,
        settings=settings,
    )


async def _harness(
    case: RecoveryFixture,
    *,
    usages: FakeWidgetUsageRepository | None = None,
    resolver: FakeWidgetResolver | None = None,
    settings: PipelineSettings | None = None,
) -> _Harness:
    usages = usages if usages is not None else FakeWidgetUsageRepository()
    resolver = resolver if resolver is not None else FakeWidgetResolver()
    notifier = FakeProgressNotifier()
    document = await case.documents.get(case.document.id)
    assert document is not None
    finisher = _finisher(
        case,
        usages,
        resolver,
        notifier,
        settings or PipelineSettings(widget_deadline_seconds=255, max_concurrency=4),
        document.generation_start_index,
    )
    return _Harness(finisher, case, usages, notifier, resolver)


async def test_pending_widget_becomes_ready_and_the_slot_is_replaced() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=uuid4())})
    harness = await _harness(case, usages=usages, resolver=resolver)

    result = await harness.finisher.finish(case.part.id)

    assert result.ready == 1
    assert result.failed == 0
    assert result.pending == 0

    part = await case.parts.get(case.part.id)
    assert part is not None and part.content is not None
    slot = _slot(part.content, "w2")
    assert slot["status"] == "ready"

    rows = usages.rows()
    assert rows[0].status is UsageStatus.READY
    assert rows[0].widget_id is not None


async def test_finish_does_not_touch_the_quota() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=uuid4())})
    harness = await _harness(case, usages=usages, resolver=resolver)
    entries_before = len(case.ledger.entries)

    await harness.finisher.finish(case.part.id)

    assert len(case.ledger.entries) == entries_before
    assert [entry.op for entry in case.ledger.entries] == [LedgerOp.RESERVE, LedgerOp.CHARGE]


async def test_second_run_is_a_noop() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=uuid4())})
    harness = await _harness(case, usages=usages, resolver=resolver)

    await harness.finisher.finish(case.part.id)
    result = await harness.finisher.finish(case.part.id)

    assert result.ready == 0
    assert result.pending == 0
    assert len(resolver.requests) == 1


async def test_resolver_error_becomes_a_fallback_slot() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver(errors=["w2"])
    harness = await _harness(case, usages=usages, resolver=resolver)

    result = await harness.finisher.finish(case.part.id)

    assert result.failed == 1
    part = await case.parts.get(case.part.id)
    assert part is not None and part.content is not None
    slot = _slot(part.content, "w2")
    assert slot["status"] == "fallback"
    assert usages.rows()[0].status is UsageStatus.FALLBACK


async def test_timeout_keeps_the_slot_pending_until_the_retry_limit() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver(delays={"w2": 5.0})
    settings = PipelineSettings(widget_deadline_seconds=1, max_concurrency=2, pending_retry_limit=2)
    harness = await _harness(case, usages=usages, resolver=resolver, settings=settings)

    first = await harness.finisher.finish(case.part.id)
    assert first.pending == 1
    assert first.failed == 0
    assert usages.rows()[0].status is UsageStatus.PENDING

    second = await harness.finisher.finish(case.part.id)
    assert second.failed == 1
    assert second.pending == 0
    assert usages.rows()[0].status is UsageStatus.FALLBACK


async def test_part_without_pending_widgets_is_a_noop() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(case)

    result = await harness.finisher.finish(case.part.id)

    assert result.ready == 0
    assert result.pending == 0
    assert result.failed == 0
    assert harness.resolver.requests == []


async def test_part_that_is_not_published_is_skipped() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver()
    harness = await _harness(case, usages=usages, resolver=resolver)
    case.parts.store_record(replace(case.part, status=PartStatus.ASSEMBLING))

    result = await harness.finisher.finish(case.part.id)

    assert result.ready == 0
    assert result.pending == 0


@pytest.mark.parametrize("older_part", [False, True])
async def test_ready_widget_is_reported_only_for_a_current_part(older_part: bool) -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=uuid4())})
    if older_part:
        await case.documents.set_generation_start(case.document.id, case.part.index + 1)
    harness = await _harness(case, usages=usages, resolver=resolver)

    result = await harness.finisher.finish(case.part.id)

    assert result.ready == 1
    assert usages.rows()[0].status is UsageStatus.READY
    events = [(event[1].value, event[3]) for event in harness.notifier.events]
    assert events == ([] if older_part else [("stage", "resolving")])


async def test_slot_resolved_by_another_run_under_the_lock_is_not_written_twice() -> None:
    """A parallel run must not overwrite the slot another run already resolved."""
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=uuid4())})
    harness = await _harness(case, usages=usages, resolver=resolver)

    # The slot was resolved by someone else while this run was resolving it.
    await usages.upsert(
        part_id=case.part.id,
        directive_ref="w2",
        widget_id=uuid4(),
        params={},
        position=1,
        status=UsageStatus.READY,
    )

    result = await harness.finisher.finish(case.part.id)

    assert result.ready == 0
    assert result.failed == 0
    assert result.pending == 0
    assert usages.rows()[0].status is UsageStatus.READY


async def test_unreadable_directive_becomes_a_fallback() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = await _publish_with_pending(case)
    await usages.upsert(
        part_id=case.part.id,
        directive_ref="w2",
        widget_id=None,
        params={"directive": "broken"},
        position=1,
        status=UsageStatus.PENDING,
    )
    resolver = FakeWidgetResolver()
    harness = await _harness(case, usages=usages, resolver=resolver)

    result = await harness.finisher.finish(case.part.id)

    assert result.failed == 1
    assert resolver.requests == []
