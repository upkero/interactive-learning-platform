"""Opt-in real ConfigAssembler probe for the six published primitives.

RUN_PRIMITIVES_LIVE=1 uv run pytest -m live tests/live/test_primitives_live.py -v
Uses the configured LLM profile; no database required. The authored cases are
not an empirical MainPass corpus, and an unavailable provider is not a pass.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from evals.primitives_corpus import load_cases
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.widgets import PrimitiveRecord
from src.app.core.settings.llm import get_llm_settings
from src.app.llm.factory import create_llm_client
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalog, PrimitiveCatalogLoader
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.primitive_params import validate_primitive_params

BACKEND = Path(__file__).resolve().parents[2]
CATALOG = json.loads((BACKEND / "resources/catalog.json").read_text())
CORPUS_CASES = os.environ.get("PRIMITIVES_CORPUS_CASES")
CASES = (
    load_cases(Path(CORPUS_CASES))
    if CORPUS_CASES
    else json.loads((BACKEND / "tests/support/fixtures/primitives/acceptance.json").read_text())["cases"]
)
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("RUN_PRIMITIVES_LIVE") != "1", reason="set RUN_PRIMITIVES_LIVE=1 to call the real model"
    ),
]


class PublishedCatalog(PrimitiveCatalogLoader):
    """Use the production JSON snapshot in place of the database loader."""

    def __init__(self) -> None:
        self._catalog = PrimitiveCatalog.from_records(
            PrimitiveRecord(
                id=item["id"],
                version=item["version"],
                description=item["description"],
                modes=item["modes"],
                params_schema=item["paramsSchema"],
                updated_at=datetime(2026, 12, 1, tzinfo=UTC),
            )
            for item in CATALOG["primitives"]
        )


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
async def test_real_model_builds_valid_published_config(case: dict[str, Any]) -> None:
    client = create_llm_client(get_llm_settings())
    try:
        loader = PublishedCatalog()
        assembler = ConfigAssembler(client, loader)
        directive = MainPassDirective(
            ref="w1",
            kind="widget",
            intent=case["intent"],
            source_span=case.get("source_span", case["intent"]),
            mode_hint=case["mode"],
            params_hint=case.get("params_hint"),
        )
        result = await assembler.build(directive)
        assert isinstance(result, ValidConfig), "model did not produce a configuration"
        assert result.primitive_id == case["primitive_id"]
        record = await loader.get_primitive(result.primitive_id)
        assert record is not None
        assert result.mode in record.modes
        Draft202012Validator(record.params_schema).validate(result.params)
        assert not validate_primitive_params(record.params_schema, result.params)
    finally:
        await client.close()
