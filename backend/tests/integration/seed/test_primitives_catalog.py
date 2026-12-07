"""Seed both the production catalog and generated test fixture into Postgres."""

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from src.app.models.primitive import Primitive
from src.app.seed.primitives_seed import seed_primitives_from_catalog
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[3]


async def test_catalog_seed_is_idempotent(session_factory: SessionFactory) -> None:
    production = BACKEND / "resources" / "catalog.json"
    fixture = BACKEND / "tests" / "support" / "fixtures" / "seed" / "three-frame-catalog.json"
    for path in (production, fixture):
        catalog = json.loads(path.read_text(encoding="utf-8"))
        async with session_factory() as session, session.begin():
            assert await seed_primitives_from_catalog(session, path) == len(catalog["primitives"])
            for item in catalog["primitives"]:
                row = await session.get(Primitive, item["id"])
                assert row is not None
                row.params_schema = {"type": "null"}
            await session.flush()
            assert await seed_primitives_from_catalog(session, path) == len(catalog["primitives"])
        async with session_factory() as session:
            for item in catalog["primitives"]:
                row = await session.get(Primitive, item["id"])
                assert row is not None
                assert row.params_schema == item["paramsSchema"]
    async with session_factory() as session:
        ids = {item["id"] for path in (production, fixture) for item in json.loads(path.read_text())["primitives"]}
        assert await session.scalar(select(func.count()).select_from(Primitive)) == len(ids)


async def test_published_catalog_bootstrap_on_clean_and_demo_database(session_factory: SessionFactory) -> None:
    from src.app.repositories.primitive_repository import PrimitiveRepository
    from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader

    production = BACKEND / "resources/catalog.json"
    demo = BACKEND / "tests/support/fixtures/seed/primitives.json"
    expected = {item["id"]: item for item in json.loads(production.read_text())["primitives"]}
    loader = PrimitiveCatalogLoader(session_factory=session_factory, primitive_repo=PrimitiveRepository)
    assert not (await loader.get()).ids
    for path in (production, production, demo, production, production):
        async with session_factory() as session, session.begin():
            await seed_primitives_from_catalog(session, path)
        loader.invalidate()
        catalog = await loader.get()
        assert expected.keys() <= catalog.ids
        for key, item in expected.items():
            record = catalog.get(key)
            assert record is not None and record.params_schema == item["paramsSchema"]
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Primitive)) == 11
