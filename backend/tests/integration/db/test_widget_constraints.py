"""Integration test 1.2.5: widget kind CHECK and report uniqueness."""

import asyncio
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.widgets import ReportReason, WidgetFormat, WidgetKind
from src.app.exceptions.widgets import WidgetConstraintError
from src.app.models.widget import Widget
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.report_repository import ReportRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.solver.library.widget_library import WidgetLibrary
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration
_BACKEND = Path(__file__).resolve().parents[3]

# A real primitive row for FK-backed config widget tests: without it the
# tests would pass only because Postgres checks the kind-fields CHECK
# before the primitive_id FK.
PRIMITIVE_ID = "test-primitive"


async def _seed_primitive(session: AsyncSession) -> None:
    """Insert one primitive the config widgets below can reference."""
    await PrimitiveRepository(session).upsert(
        primitive_id=PRIMITIVE_ID,
        version="0.1.0",
        description="Primitive used by widget constraint tests.",
        modes=["single"],
        params_schema={},
    )


async def test_code_widget_without_source_tsx_fails(session_factory: SessionFactory) -> None:
    """Inserting a code widget without source_tsx/compiled_js must hit the CHECK."""
    async with session_factory() as session, session.begin():
        repository = WidgetRepository(session)
        with pytest.raises(WidgetConstraintError):
            await repository.create(kind=WidgetKind.CODE)


async def test_config_widget_without_primitive_fails(session_factory: SessionFactory) -> None:
    """A config widget without primitive_id must hit the kind-fields CHECK."""
    async with session_factory() as session, session.begin():
        repository = WidgetRepository(session)
        with pytest.raises(WidgetConstraintError):
            await repository.create(kind=WidgetKind.CONFIG, mode="m", params={"a": 1})


async def test_config_widget_without_mode_fails(session_factory: SessionFactory) -> None:
    """A config widget without mode must hit the kind-fields CHECK."""
    async with session_factory() as session, session.begin():
        await _seed_primitive(session)
        repository = WidgetRepository(session)
        with pytest.raises(WidgetConstraintError):
            await repository.create(kind=WidgetKind.CONFIG, primitive_id=PRIMITIVE_ID, params={"a": 1})


async def test_config_widget_without_params_fails(session_factory: SessionFactory) -> None:
    """A config widget with params=None (SQL NULL) must hit the kind-fields CHECK.

    This only holds when JSONB binds Python None as SQL NULL
    (``none_as_null``): JSON ``null`` would satisfy ``params IS NOT NULL``.
    """
    async with session_factory() as session, session.begin():
        await _seed_primitive(session)
        repository = WidgetRepository(session)
        with pytest.raises(WidgetConstraintError):
            await repository.create(kind=WidgetKind.CONFIG, primitive_id=PRIMITIVE_ID, mode="m", params=None)


async def test_code_widget_params_is_sql_null(session_factory: SessionFactory) -> None:
    """A code widget stores params as SQL NULL, not JSON ``null``."""
    async with session_factory() as session, session.begin():
        widget = await WidgetRepository(session).create(kind=WidgetKind.CODE, source_tsx="t", compiled_js="j")
        params_type = await session.scalar(select(func.jsonb_typeof(Widget.params)).where(Widget.id == widget.id))
    # jsonb_typeof returns NULL for a SQL NULL argument.
    assert params_type is None


async def test_save_code_stores_the_generated_component(
    session_factory: SessionFactory,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    """A generated code widget is stored with its source, the compiled module and the version."""
    _, _, part_id = part_ids
    library = WidgetLibrary(
        session_factory=session_factory,
        widget_repo=WidgetRepository,
        widget_desc_repo=None,  # type: ignore[arg-type]
        widget_usage_repo=WidgetUsageRepository,
        primitive_repo=PrimitiveRepository,
    )

    widget_id = await library.save_code(
        primitive_id=None,
        mode="steps",
        params={"categories": "A,B,C"},
        source_tsx="export default function Widget() { return null; }",
        compiled_js="compiled js",
        version=1,
        part_id=part_id,
    )

    async with session_factory() as session, session.begin():
        stored = await session.get(Widget, widget_id)

    assert stored is not None
    assert stored.kind == WidgetKind.CODE.value
    assert stored.source_tsx == "export default function Widget() { return null; }"
    assert stored.compiled_js == "compiled js"
    assert stored.params == {"categories": "A,B,C"}
    assert stored.mode == "steps"
    assert stored.primitive_id is None
    assert stored.version == 1
    assert stored.created_from_part_id == part_id


async def test_second_report_from_same_user_conflicts(session_factory: SessionFactory) -> None:
    """The (widget_id, user_id) uniqueness blocks a duplicate complaint."""
    async with session_factory() as session, session.begin():
        user = await UserRepository(session).create(email="report@grasp.test", password_hash="hash", monthly_limit=20)
        widget = await WidgetRepository(session).create(kind=WidgetKind.CODE, source_tsx="x", compiled_js="y")
        repository = ReportRepository(session)
        first = await repository.create_if_not_exists(widget_id=widget.id, user_id=user.id, reason=ReportReason.BROKEN)
        assert first is not None
        second = await repository.create_if_not_exists(widget_id=widget.id, user_id=user.id, reason=ReportReason.BROKEN)
        assert second is None


async def test_raw_duplicate_report_violates_uniqueness(session_factory: SessionFactory) -> None:
    """A direct second insert of the same report raises IntegrityError."""
    from sqlalchemy import insert

    from src.app.models.report import Report

    async with session_factory() as session, session.begin():
        user = await UserRepository(session).create(email="report2@grasp.test", password_hash="hash", monthly_limit=20)
        widget = await WidgetRepository(session).create(kind=WidgetKind.CODE, source_tsx="x", compiled_js="y")
        repository = ReportRepository(session)
        await repository.create_if_not_exists(widget_id=widget.id, user_id=user.id, reason=ReportReason.BROKEN)
        stmt = insert(Report).values(widget_id=widget.id, user_id=user.id, reason="broken")
        with pytest.raises(IntegrityError):
            await session.execute(stmt)


async def test_widget_format_downgrade_refuses_to_lose_published_programs(session_factory: SessionFactory) -> None:
    program = {"version": 2, "frames": [{"nodes": [{"kind": "heading", "text": "Test"}]}]}
    async with session_factory() as session, session.begin():
        widget = await WidgetRepository(session).create(
            kind=WidgetKind.CODE, format=WidgetFormat.GRASP_JSON, format_version=2, widget_program=program
        )
    config = Config(str(_BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND / "migrations"))
    with pytest.raises(DBAPIError, match="Cannot downgrade 0012 while JSON v2 widgets exist"):
        await asyncio.to_thread(command.downgrade, config, "0011_scoped_generation_progress")

    async with session_factory() as session:
        assert await session.scalar(text("SELECT version_num FROM alembic_version")) == "0012_widget_program_formats"
        saved = await WidgetRepository(session).get(widget.id)
        assert saved is not None
        assert saved.widget_program == program
        assert saved.compiled_js is None
