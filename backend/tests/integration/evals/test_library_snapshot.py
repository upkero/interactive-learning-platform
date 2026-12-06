"""The versioned snapshot preserves real pgvector rows in an empty library."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine

from evals.load_library import export_snapshot, read_snapshot, restore_snapshot, verify_loaded
from src.app.bootstrap.container import ApplicationContainer
from src.app.models.widget import Widget
from src.app.models.widget_description import EMBEDDING_DIM, WidgetDescription
from src.app.repositories.widget_repository import WidgetRepository

pytestmark = pytest.mark.integration


async def test_round_trip_snapshot(db: AsyncEngine, container: ApplicationContainer, tmp_path: Path) -> None:
    async with container.session_factory() as session, session.begin():
        widget = Widget(kind="code", format="grasp-json", format_version=2, widget_program={"version": 2})
        session.add(widget)
        await session.flush()
        widget_id = widget.id
        original = datetime(2026, 1, 1, tzinfo=UTC)
        session.add_all(
            [
                WidgetDescription(
                    id=UUID(int=2),
                    widget_id=widget_id,
                    text="Original main description",
                    embedding=[0.1] * EMBEDDING_DIM,
                    created_at=original,
                ),
                WidgetDescription(
                    id=UUID(int=1),
                    widget_id=widget_id,
                    text="Newer main description",
                    embedding=[0.1] * EMBEDDING_DIM,
                    created_at=original + timedelta(days=1),
                ),
            ]
        )
    async with container.session_factory() as session:
        before = (await WidgetRepository(session).get_many_with_main_description([widget_id]))[widget_id].description
    assert before == "Original main description"
    path = tmp_path / "snapshot.jsonl"
    await export_snapshot(container, path)
    snapshot = read_snapshot(container, path)
    assert len(snapshot) == 1
    assert snapshot[0].descriptions[0].embedding[0] == pytest.approx(0.1)
    with pytest.raises(ValueError, match="empty widget library"):
        await restore_snapshot(container, path)
    async with container.session_factory() as session, session.begin():
        await session.execute(delete(Widget))
    await restore_snapshot(container, path)
    await verify_loaded(container, snapshot)
    async with container.session_factory() as session:
        restored = await WidgetRepository(session).get_many_with_main_description([widget_id])
    assert restored[widget_id].description == before
