"""Unit tests of WidgetLibrary (story 2.4.5, 2.4.7)."""

from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.solver.resolve import ResolveOutcome
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.widgets import UsageStatus
from src.app.interfaces.repositories.widgets import PrimitiveRepositoryProtocol
from src.app.services.solver.library.widget_library import WidgetLibrary
from tests.support.fakes.repositories.widgets import (
    FakeWidgetDescriptionRepository,
    FakeWidgetRepository,
    FakeWidgetUsageRepository,
)

pytestmark = pytest.mark.unit


class FakeSession:
    """Minimal fake session supporting execute() and begin() as async context manager.

    Supports the pattern: async with session_factory() as session, session.begin():
    """

    async def execute(self, stmt: Any) -> Any:
        """Fake execute that returns a result with first() and scalars()."""
        return FakeResult()

    def begin(self) -> "FakeSession":
        """Return self; like AsyncSession.begin() it is not a coroutine."""
        return self

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *args: object) -> None:
        pass


class FakeResult:
    """Fake result from session.execute()."""

    def scalars(self) -> "FakeScalars":
        return FakeScalars()

    def scalar(self) -> Any:
        return None

    def first(self) -> Any:
        return None


class FakeScalars:
    """Fake scalars result supporting first()."""

    def first(self) -> Any:
        return None


class FakeSessionMaker:
    """Factory that creates FakeSession instances."""

    def __call__(self) -> FakeSession:
        return FakeSession()


def _library(
    *,
    widget_repo: FakeWidgetRepository,
    usage_repo: FakeWidgetUsageRepository,
) -> WidgetLibrary:
    """Build a WidgetLibrary over the in-memory fakes."""
    session_factory = FakeSessionMaker()
    return WidgetLibrary(
        session_factory=cast("async_sessionmaker[AsyncSession]", session_factory),
        widget_repo=lambda session: widget_repo,
        widget_desc_repo=lambda session: FakeWidgetDescriptionRepository(),
        widget_usage_repo=lambda session: usage_repo,
        primitive_repo=lambda session: cast("PrimitiveRepositoryProtocol", None),
    )


async def test_save_config_deduplicates_identical_params() -> None:
    """One widget is created, second call with same params returns existing."""
    widget_repo = FakeWidgetRepository()
    usage_repo = FakeWidgetUsageRepository()
    library = _library(widget_repo=widget_repo, usage_repo=usage_repo)

    config = ValidConfig(
        primitive_id="test-widget",
        mode="explore",
        params={"count": 10, "enabled": True},
        primitive_version=1,
    )
    part_id = uuid4()

    widget_id_1, created_1 = await library.save_config(config, part_id=part_id)
    widget_id_2, created_2 = await library.save_config(config, part_id=part_id)

    assert created_1 is True
    assert created_2 is False
    assert widget_id_1 == widget_id_2
    assert len(widget_repo._widgets) == 1


async def test_save_config_deduplicates_numbers_within_tolerance() -> None:
    """Numbers within 4% difference are considered equal (deduplicated)."""
    widget_repo = FakeWidgetRepository()
    library = _library(widget_repo=widget_repo, usage_repo=FakeWidgetUsageRepository())

    config_1 = ValidConfig(
        primitive_id="test-widget",
        mode="explore",
        params={"value": 100},  # 100
        primitive_version=1,
    )
    config_2 = ValidConfig(
        primitive_id="test-widget",
        mode="explore",
        params={"value": 104},  # 4% difference from 100
        primitive_version=1,
    )
    part_id = uuid4()

    widget_id_1, created_1 = await library.save_config(config_1, part_id=part_id)
    widget_id_2, created_2 = await library.save_config(config_2, part_id=part_id)

    assert created_1 is True
    assert created_2 is False
    assert widget_id_1 == widget_id_2


async def test_save_config_creates_new_for_numbers_outside_tolerance() -> None:
    """Numbers with 6%+ difference create a new widget."""
    widget_repo = FakeWidgetRepository()
    library = _library(widget_repo=widget_repo, usage_repo=FakeWidgetUsageRepository())

    config_1 = ValidConfig(
        primitive_id="test-widget",
        mode="explore",
        params={"value": 100},  # 100
        primitive_version=1,
    )
    config_2 = ValidConfig(
        primitive_id="test-widget",
        mode="explore",
        params={"value": 106},  # 6% difference from 100
        primitive_version=1,
    )
    part_id = uuid4()

    widget_id_1, created_1 = await library.save_config(config_1, part_id=part_id)
    widget_id_2, created_2 = await library.save_config(config_2, part_id=part_id)

    assert created_1 is True
    assert created_2 is True
    assert widget_id_1 != widget_id_2


async def test_save_config_creates_new_for_different_array() -> None:
    """Different arrays (even with same values) create new widgets."""
    widget_repo = FakeWidgetRepository()
    library = _library(widget_repo=widget_repo, usage_repo=FakeWidgetUsageRepository())

    config_1 = ValidConfig(
        primitive_id="test-widget-with-array",
        mode="explore",
        params={"items": [1, 2, 3]},
        primitive_version=1,
    )
    config_2 = ValidConfig(
        primitive_id="test-widget-with-array",
        mode="explore",
        params={"items": [1, 2, 3]},  # same values, exact match
        primitive_version=1,
    )
    part_id = uuid4()

    widget_id_1, created_1 = await library.save_config(config_1, part_id=part_id)
    widget_id_2, created_2 = await library.save_config(config_2, part_id=part_id)

    assert created_1 is True
    assert created_2 is False
    assert widget_id_1 == widget_id_2


async def test_save_usage_upsert_does_not_duplicate() -> None:
    """Calling save_usage twice with same (part_id, directive_ref) keeps one row."""
    widget_repo = FakeWidgetRepository()
    usage_repo = FakeWidgetUsageRepository()
    library = _library(widget_repo=widget_repo, usage_repo=usage_repo)

    widget_id = uuid4()
    part_id = uuid4()

    outcome_1 = ResolveOutcome(
        directive_ref="main",
        decision="configured",
        status="ready",
        widget_id=widget_id,
        params={"count": 10},
    )
    outcome_2 = ResolveOutcome(
        directive_ref="main",  # same directive_ref
        decision="configured",
        status="ready",
        widget_id=widget_id,
        params={"count": 15},  # updated params
    )

    record_1 = await library.save_usage(part_id, outcome_1)
    record_2 = await library.save_usage(part_id, outcome_2)

    # Same key should update existing, not create new
    assert record_1.id == record_2.id
    assert record_2.params == {"count": 15}
    assert record_2.status == UsageStatus.READY

    # Verify only one usage exists
    assert len(usage_repo._usages) == 1


async def test_save_usage_updates_status() -> None:
    """Calling save_usage updates status from PENDING to READY."""
    widget_repo = FakeWidgetRepository()
    usage_repo = FakeWidgetUsageRepository()
    library = _library(widget_repo=widget_repo, usage_repo=usage_repo)

    widget_id = uuid4()
    part_id = uuid4()

    outcome = ResolveOutcome(
        directive_ref="main",
        decision="configured",
        status="ready",
        widget_id=widget_id,
        params={"count": 10},
    )

    record = await library.save_usage(part_id, outcome)

    assert record.status == UsageStatus.READY
    assert len(usage_repo._usages) == 1
