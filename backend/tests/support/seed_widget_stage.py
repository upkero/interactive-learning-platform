"""Seed the isolated CI staging database with a published material."""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from src.app.core.security import hash_password
from src.app.core.settings.app import get_app_settings
from src.app.db.session import build_engine, build_session_factory
from src.app.models.document import Document
from src.app.models.document_part import DocumentPart
from src.app.models.user import User
from src.app.models.user_material import UserMaterial
from src.app.models.widget import Widget


async def seed(material: dict[str, Any]) -> None:
    content = material["content"]
    document_id = UUID(material["document_id"])
    engine = build_engine(get_app_settings().db_url)
    try:
        async with build_session_factory(engine).begin() as session:
            user = User(
                email="widget-stage@example.com",
                locale="en",
                password_hash=hash_password("widget-stage-ci-password"),
            )
            session.add(user)
            await session.flush()
            session.add(
                Document(
                    id=document_id,
                    owner_id=user.id,
                    title=material["title"],
                    source_type="upload",
                    object_key="widget-stage/source.md",
                    mime_type="text/markdown",
                    size_bytes=1,
                    checksum="0" * 64,
                    status="done",
                )
            )
            await session.flush()
            session.add(UserMaterial(user_id=user.id, document_id=document_id, role="owner"))
            for payload in content["widgets"].values():
                session.add(
                    Widget(
                        id=UUID(payload["widget_id"]),
                        kind=payload["kind"],
                        mode=payload.get("mode"),
                        params=payload.get("params"),
                        labels=payload.get("labels"),
                        format=payload.get("format"),
                        format_version=payload.get("format_version"),
                        widget_program=payload.get("widget_program"),
                        source_tsx="export default () => null" if payload.get("compiled_js") else None,
                        compiled_js=payload.get("compiled_js"),
                    )
                )
            session.add(
                DocumentPart(
                    id=UUID(material["id"]),
                    document_id=document_id,
                    index=0,
                    title=material["title"],
                    topic_ids=[],
                    source_markdown=content["markdown"],
                    token_count=1,
                    status="published",
                    content=content,
                )
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))))
