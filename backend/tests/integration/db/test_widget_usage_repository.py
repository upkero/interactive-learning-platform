"""Integration tests for widget_usage_repository upsert (story 2.4.7)."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import func, select

from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.widgets import UsageStatus, WidgetKind, WidgetUsageDraft
from src.app.models.widget import Widget
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.solver.library.widget_library import WidgetLibrary
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


async def _primitive(session_factory: SessionFactory, primitive_id: str) -> None:
    async with session_factory() as session, session.begin():
        await PrimitiveRepository(session).upsert(
            primitive_id=primitive_id,
            version="1.0.0",
            description=primitive_id,
            modes=["explore"],
            params_schema={},
        )


async def _config_widget(session_factory: SessionFactory, *, primitive_id: str) -> UUID:
    async with session_factory() as session, session.begin():
        widget = await WidgetRepository(session).create(
            kind=WidgetKind.CONFIG,
            primitive_id=primitive_id,
            mode="explore",
            params={},
        )
    return widget.id


async def test_upsert_many_does_not_duplicate(
    session_factory: SessionFactory,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    """Two calls to upsert_many for the same (part_id, directive_ref) leave one row."""
    _, _, part_id = part_ids
    await _primitive(session_factory, "upsert-primitive")
    widget_id = await _config_widget(session_factory, primitive_id="upsert-primitive")

    first = WidgetUsageDraft(
        directive_ref="w1",
        position=0,
        widget_id=widget_id,
        params={"count": 10},
        status=UsageStatus.READY,
    )
    second = WidgetUsageDraft(
        directive_ref="w1",
        position=1,
        widget_id=widget_id,
        params={"count": 20},
        status=UsageStatus.FALLBACK,
    )

    async with session_factory() as session, session.begin():
        usage_repo = WidgetUsageRepository(session)
        created = await usage_repo.upsert_many(part_id, [first])
        await usage_repo.upsert_many(part_id, [second])

        rows = await session.execute(
            select(WidgetUsage).where(WidgetUsage.part_id == part_id, WidgetUsage.directive_ref == "w1")
        )
        stored = rows.scalars().all()

        count = await session.execute(
            select(func.count())
            .select_from(WidgetUsage)
            .where(WidgetUsage.part_id == part_id, WidgetUsage.directive_ref == "w1")
        )
        total = count.scalar()

    assert total == 1
    assert len(stored) == 1
    assert stored[0].id == created[0].id
    assert stored[0].params == {"count": 20}
    assert stored[0].position == 1
    assert stored[0].status == UsageStatus.FALLBACK.value


async def test_upsert_many_keeps_rows_of_other_directives(
    session_factory: SessionFactory,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    """An upsert of one directive does not touch the rows of the other directives."""
    _, _, part_id = part_ids
    await _primitive(session_factory, "upsert-primitive")
    widget_id = await _config_widget(session_factory, primitive_id="upsert-primitive")

    async with session_factory() as session, session.begin():
        usage_repo = WidgetUsageRepository(session)
        await usage_repo.upsert_many(
            part_id,
            [
                WidgetUsageDraft(
                    directive_ref="w1",
                    position=0,
                    widget_id=widget_id,
                    params={"count": 1},
                    status=UsageStatus.READY,
                ),
                WidgetUsageDraft(
                    directive_ref="w2",
                    position=1,
                    widget_id=widget_id,
                    params={"count": 2},
                    status=UsageStatus.READY,
                ),
            ],
        )

    async with session_factory() as session, session.begin():
        usage_repo = WidgetUsageRepository(session)
        await usage_repo.upsert_many(
            part_id,
            [
                WidgetUsageDraft(
                    directive_ref="w1",
                    position=0,
                    widget_id=widget_id,
                    params={"count": 42},
                    status=UsageStatus.READY,
                )
            ],
        )
        rows = await session.execute(select(WidgetUsage).where(WidgetUsage.part_id == part_id))
        stored = {row.directive_ref: row for row in rows.scalars().all()}

    assert set(stored) == {"w1", "w2"}
    assert stored["w1"].params == {"count": 42}
    assert stored["w2"].params == {"count": 2}


async def test_save_config_twice_creates_one_widget(
    session_factory: SessionFactory,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    """Two save_config calls with equal params create one widget (advisory lock and deduplication)."""
    _, _, part_id = part_ids
    await _primitive(session_factory, "save-config-primitive")

    library = WidgetLibrary(
        session_factory=session_factory,
        widget_repo=WidgetRepository,
        widget_desc_repo=None,  # type: ignore[arg-type]
        widget_usage_repo=WidgetUsageRepository,
        primitive_repo=PrimitiveRepository,
    )

    config = ValidConfig(
        primitive_id="save-config-primitive",
        mode="explore",
        params={"value": 100},
        primitive_version=1,
    )

    widget_id_1, created_1 = await library.save_config(config, part_id=part_id)
    widget_id_2, created_2 = await library.save_config(config, part_id=part_id)

    assert created_1 is True
    assert created_2 is False
    assert widget_id_1 == widget_id_2

    async with session_factory() as session:
        rows = await session.execute(select(Widget).where(Widget.primitive_id == "save-config-primitive"))
        stored = rows.scalars().all()

    assert len(stored) == 1
    assert stored[0].id == widget_id_1


async def test_parallel_save_config_creates_one_widget(
    session_factory: SessionFactory,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    """Two parallel save_config calls with equal params create one widget."""
    _, _, part_id = part_ids
    await _primitive(session_factory, "parallel-save-primitive")

    library = WidgetLibrary(
        session_factory=session_factory,
        widget_repo=WidgetRepository,
        widget_desc_repo=None,  # type: ignore[arg-type]
        widget_usage_repo=WidgetUsageRepository,
        primitive_repo=PrimitiveRepository,
    )

    config = ValidConfig(
        primitive_id="parallel-save-primitive",
        mode="explore",
        params={"value": 100},
        primitive_version=1,
    )

    first, second = await asyncio.gather(
        library.save_config(config, part_id=part_id),
        library.save_config(config, part_id=part_id),
    )

    widget_id_1, created_1 = first
    widget_id_2, created_2 = second

    assert widget_id_1 == widget_id_2
    assert sorted([created_1, created_2]) == [False, True]

    async with session_factory() as session:
        rows = await session.execute(select(Widget).where(Widget.primitive_id == "parallel-save-primitive"))
        stored = rows.scalars().all()

    assert len(stored) == 1
    assert stored[0].id == widget_id_1
