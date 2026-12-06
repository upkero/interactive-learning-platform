"""The versioned snapshot preserves real pgvector rows in an empty library."""

from pathlib import Path

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine

from evals.load_library import export_snapshot, read_snapshot, restore_snapshot, verify_loaded
from src.app.bootstrap.container import ApplicationContainer
from src.app.models.widget import Widget
from src.app.models.widget_description import EMBEDDING_DIM, WidgetDescription

pytestmark = pytest.mark.integration


async def test_round_trip_snapshot(db: AsyncEngine, container: ApplicationContainer, tmp_path: Path) -> None:
    async with container.session_factory() as session, session.begin():
        widget = Widget(kind="code", format="grasp-json", format_version=2, widget_program={"version": 2})
        session.add(widget)
        await session.flush()
        session.add(
            WidgetDescription(
                widget_id=widget.id,
                text="Illustrative algorithm",
                embedding=[0.1] * EMBEDDING_DIM,
            )
        )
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
