"""Export or restore the widget search index in a dedicated evaluation DB."""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.bootstrap.container import ApplicationContainer
from src.app.models.widget import Widget
from src.app.models.widget_description import WidgetDescription

_WIDGET_FIELDS = (
    "kind",
    "primitive_id",
    "mode",
    "params",
    "labels",
    "source_tsx",
    "compiled_js",
    "format",
    "format_version",
    "widget_program",
    "version",
)


async def snapshot_rows(session: AsyncSession) -> list[dict[str, Any]]:
    widgets = (await session.scalars(select(Widget).where(Widget.status == "active").order_by(Widget.id))).all()
    descriptions = (
        await session.scalars(
            select(WidgetDescription)
            .join(Widget)
            .where(Widget.status == "active")
            .order_by(WidgetDescription.widget_id, WidgetDescription.id)
        )
    ).all()
    by_widget: dict[UUID, list[dict[str, Any]]] = {}
    for description in descriptions:
        by_widget.setdefault(description.widget_id, []).append(
            {
                "id": str(description.id),
                "text": description.text,
                "is_paraphrase": description.is_paraphrase,
                "embedding": [float(value) for value in description.embedding],
            }
        )
    return [
        {
            "id": str(widget.id),
            **{field: getattr(widget, field) for field in _WIDGET_FIELDS},
            "descriptions": by_widget.get(widget.id, []),
        }
        for widget in widgets
    ]


def read_snapshot(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("The snapshot must contain distinct widget IDs and at least one widget")
    return rows


async def run(path: Path, export: bool) -> None:
    container = ApplicationContainer()
    try:
        async with container.session_factory() as session, session.begin():
            if export:
                rows = await snapshot_rows(session)
                if not rows:
                    raise ValueError("The training run produced no active widgets")
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("x", encoding="utf-8") as output:
                    for row in rows:
                        output.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                return

            rows = read_snapshot(path)
            if await snapshot_rows(session) == rows:
                return
            if await session.scalar(select(Widget.id).limit(1)) is not None:
                raise ValueError("Restore requires an empty widget library")
            for row in rows:
                session.add(Widget(id=UUID(row["id"]), **{field: row[field] for field in _WIDGET_FIELDS}))
            await session.flush()
            for row in rows:
                for description in row["descriptions"]:
                    fields = {**description, "id": UUID(description["id"])}
                    session.add(WidgetDescription(widget_id=UUID(row["id"]), **fields))
    finally:
        await container.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.snapshot, args.export))


if __name__ == "__main__":
    main()
