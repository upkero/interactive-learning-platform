"""Export the active search library or restore it in a clean evaluation DB."""

import argparse
import asyncio
from datetime import UTC
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from evals.datasets_io import SNAPSHOT, read_jsonl, write_jsonl
from evals.report import digest
from src.app.bootstrap.container import ApplicationContainer
from src.app.core.settings.app import get_app_settings
from src.app.models.widget import Widget
from src.app.models.widget_description import EMBEDDING_DIM, WidgetDescription
from src.app.seed.primitives_seed import DEFAULT_CATALOG_PATH, seed_primitives_from_catalog


class Description(BaseModel):
    id: UUID
    text: str = Field(min_length=1)
    is_paraphrase: bool
    created_at: AwareDatetime
    embedding: list[FiniteFloat] = Field(min_length=EMBEDDING_DIM, max_length=EMBEDDING_DIM)


class SnapshotWidget(BaseModel):
    id: UUID
    kind: str
    primitive_id: str | None
    mode: str | None
    params: dict[str, Any] | None
    labels: dict[str, Any] | None
    source_tsx: str | None
    compiled_js: str | None
    format: str | None
    format_version: int | None
    widget_program: dict[str, Any] | None
    version: int
    descriptions: list[Description]


def require_eval_database() -> None:
    settings = get_app_settings()
    db = make_url(str(settings.db_url)).database or ""
    if settings.environment == "production" or not db.startswith("grasp_eval"):
        raise ValueError("Set DB_URL to an isolated database named grasp_eval*.")


def snapshot_header(container: ApplicationContainer) -> dict[str, Any]:
    settings = container.embeddings_settings
    return {
        "version": 2,
        "embedding_model": settings.provider,
        "embedding_revision": settings.revision,
        "catalog_sha256": digest(DEFAULT_CATALOG_PATH),
    }


def read_snapshot(container: ApplicationContainer, path: Path) -> list[SnapshotWidget]:
    header, *rows = read_jsonl(path)
    if header != snapshot_header(container):
        raise ValueError("Snapshot version or embedding configuration does not match the application.")
    data = [SnapshotWidget.model_validate(row) for row in rows]
    ids = {row.id for row in data}
    description_ids = [description.id for row in data for description in row.descriptions]
    if not data or len(ids) != len(data) or len(set(description_ids)) != len(description_ids):
        raise ValueError("Snapshot must contain widgets with distinct widget and description IDs.")
    if any(not any(item.embedding) for row in data for item in row.descriptions):
        raise ValueError("Snapshot descriptions must have nonzero embeddings.")
    return data


async def library_rows(container: ApplicationContainer) -> list[SnapshotWidget]:
    async with container.session_factory() as session, session.begin():
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        widgets = (await session.scalars(select(Widget).where(Widget.status == "active").order_by(Widget.id))).all()
        descriptions = (
            await session.scalars(
                select(WidgetDescription).join(Widget).where(Widget.status == "active").order_by(WidgetDescription.id)
            )
        ).all()
        grouped: dict[UUID, list[Description]] = {}
        for row in descriptions:
            grouped.setdefault(row.widget_id, []).append(
                Description(
                    id=row.id,
                    text=row.text,
                    is_paraphrase=row.is_paraphrase,
                    created_at=row.created_at.astimezone(UTC),
                    embedding=list(map(float, row.embedding)),
                )
            )
        return [
            SnapshotWidget(
                **{field: getattr(widget, field) for field in SnapshotWidget.model_fields if field != "descriptions"},
                descriptions=grouped.get(widget.id, []),
            )
            for widget in widgets
        ]


async def verify_loaded(container: ApplicationContainer, snapshot: list[SnapshotWidget]) -> None:
    if await library_rows(container) != sorted(snapshot, key=lambda row: row.id):
        raise ValueError("The evaluation DB library differs from the snapshot. Restore it in a clean DB.")


async def export_snapshot(container: ApplicationContainer, path: Path) -> None:
    rows = await library_rows(container)
    if not rows:
        raise ValueError("The evaluation library has no active widgets.")
    write_jsonl(path, [snapshot_header(container), *(row.model_dump(mode="json") for row in rows)])


async def restore_snapshot(container: ApplicationContainer, path: Path) -> None:
    rows = read_snapshot(container, path)
    async with container.session_factory() as session, session.begin():
        await session.execute(text("LOCK TABLE widgets IN SHARE ROW EXCLUSIVE MODE"))
        if await session.scalar(select(Widget.id).limit(1)) is not None:
            raise ValueError("Snapshot import requires an empty widget library.")
        await seed_primitives_from_catalog(session, DEFAULT_CATALOG_PATH)
        session.add_all(Widget(**row.model_dump(exclude={"descriptions"})) for row in rows)
        await session.flush()
        session.add_all(
            WidgetDescription(widget_id=row.id, **description.model_dump())
            for row in rows
            for description in row.descriptions
        )


async def run(path: Path, *, export: bool) -> None:
    require_eval_database()
    container = ApplicationContainer()
    try:
        if export:
            await export_snapshot(container, path)
        else:
            await restore_snapshot(container, path)
    finally:
        await container.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.snapshot, export=args.export))


if __name__ == "__main__":
    main()
