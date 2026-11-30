"""Unit tests of the atomic part publisher (story 2.7.1)."""

from dataclasses import replace
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.pipeline.page_content import PageContent
from src.app.contracts.quota import LedgerOp
from src.app.contracts.widgets import UsageStatus
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from tests.support.fakes.repositories.widgets import FakeWidgetUsageRepository
from tests.support.fixtures.pipeline import build_context, pending_widget, ready_widget, widget_directive
from tests.support.fixtures.solver import RecoveryFixture, build_recovery

pytestmark = pytest.mark.unit


def _publisher(case: RecoveryFixture, usages: FakeWidgetUsageRepository) -> PartPublisher:
    return PartPublisher(
        session_factory=cast(async_sessionmaker[AsyncSession], lambda: case.session),
        parts_factory=lambda _: case.parts,
        usages_factory=lambda _: usages,
        ledger=case.quota,
        documents_factory=lambda _: case.documents,
        outbox=lambda _: case.outbox,
    )


def _content() -> PageContent:
    return PageContent(
        title="Установление TCP-соединения",
        markdown="## Тройное рукопожатие",
        key_terms=("SYN",),
        widgets={"w1": {"status": "ready"}},
        quizzes=({"key": "abc123abc123", "ref": "q1"},),
        answer_keys={"abc123abc123": {"correct_id": "a"}},
    )


async def test_publish_writes_content_usages_and_charges_the_quota_once() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    case.parts.store_record(replace(case.part, status=PartStatus.ASSEMBLING))
    usages = FakeWidgetUsageRepository()
    publisher = _publisher(case, usages)
    ready = widget_directive("w1")
    pending = widget_directive("w2")
    context = build_context(part_id=case.part.id, document_id=case.document.id)
    content = _content()

    published = await publisher.publish(
        context,
        content,
        {"w1": ready_widget(ready), "w2": pending_widget(pending)},
        {"w1": 0, "w2": 1},
    )

    assert published is True
    part = await case.parts.get(case.part.id)
    assert part is not None and part.status is PartStatus.PUBLISHED
    assert part.content == content.to_payload()
    assert part.published_at is not None

    rows = usages.rows()
    assert [(row.directive_ref, row.status, row.position) for row in rows] == [
        ("w1", UsageStatus.READY, 0),
        ("w2", UsageStatus.PENDING, 1),
    ]
    assert rows[0].widget_id is not None
    assert [entry.op for entry in case.ledger.entries] == [LedgerOp.RESERVE, LedgerOp.CHARGE]


async def test_pending_usage_keeps_the_serialized_directive_and_the_fallback() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    case.parts.store_record(replace(case.part, status=PartStatus.ASSEMBLING))
    usages = FakeWidgetUsageRepository()
    publisher = _publisher(case, usages)
    pending = widget_directive("w2", intent="Состояния соединения")

    await publisher.publish(
        build_context(part_id=case.part.id, document_id=case.document.id),
        _content(),
        {"w2": pending_widget(pending)},
        {"w2": 3},
    )

    (row,) = usages.rows()
    assert row.status is UsageStatus.PENDING
    assert row.position == 3
    assert row.params is not None
    assert row.params["directive"]["ref"] == "w2"
    assert row.params["directive"]["intent"] == "Состояния соединения"
    assert row.params["fallback"] == {"type": "text", "text": "Виджет не готов"}


async def test_repeated_publish_is_a_full_noop() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    case.parts.store_record(replace(case.part, status=PartStatus.ASSEMBLING))
    usages = FakeWidgetUsageRepository()
    publisher = _publisher(case, usages)
    context = build_context(part_id=case.part.id, document_id=case.document.id)
    ready = widget_directive("w1")
    content = _content()

    assert await publisher.publish(context, content, {"w1": ready_widget(ready)}, {"w1": 0}) is True
    assert await publisher.publish(context, content, {"w1": ready_widget(ready)}, {"w1": 0}) is False

    part = await case.parts.get(case.part.id)
    assert part is not None and part.status is PartStatus.PUBLISHED
    assert len(usages.rows()) == 1
    assert [entry.op for entry in case.ledger.entries] == [LedgerOp.RESERVE, LedgerOp.CHARGE]


async def test_publish_of_a_part_in_another_stage_writes_no_usage() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = FakeWidgetUsageRepository()
    publisher = _publisher(case, usages)
    ready = widget_directive("w1")

    published = await publisher.publish(
        build_context(part_id=case.part.id, document_id=case.document.id),
        _content(),
        {"w1": ready_widget(ready)},
        {"w1": 0},
    )

    assert published is False
    assert usages.rows() == []
    part = await case.parts.get(case.part.id)
    assert part is not None and part.status is PartStatus.QUEUED
    assert [entry.op for entry in case.ledger.entries] == [LedgerOp.RESERVE]


async def test_publish_of_an_unknown_part_is_a_noop() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    usages = FakeWidgetUsageRepository()
    publisher = _publisher(case, usages)

    published = await publisher.publish(
        build_context(part_id=uuid4(), document_id=case.document.id),
        _content(),
        {},
        {},
    )

    assert published is False
    assert usages.rows() == []
