"""The same relationship regressions must fail in both language runtimes."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from jsonschema import Draft202012Validator

from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.widgets import PrimitiveRecord
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader
from src.app.services.solver.resolver.config_validator import ConfigValidator
from src.app.services.solver.resolver.primitive_params import validate_primitive_params
from tests.support.fakes.llm.llm_client import FakeLLMClient

BACKEND = Path(__file__).resolve().parents[5]
CATALOG = {row["id"]: row for row in json.loads((BACKEND / "resources/catalog.json").read_text())["primitives"]}
CASES = json.loads((BACKEND / "tests/support/fixtures/primitives/semantic_cases.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=[row["id"] for row in CASES])
def test_same_cross_field_contract_as_frontend(case: dict[str, Any]) -> None:
    schema = CATALOG[case["primitive_id"]]["paramsSchema"]
    Draft202012Validator(schema).validate(case["params"])
    issues = validate_primitive_params(schema, case["params"])
    assert (not issues) == case["valid"]


def test_rejects_non_finite_numbers_and_unknown_contract_versions() -> None:
    assert validate_primitive_params({"type": "object"}, {"nested": [{"value": float("nan")}]})
    assert validate_primitive_params({"x-grasp-constraints": {"version": 2}}, {})


async def test_invalid_relations_stop_before_cheap_model() -> None:
    case = next(row for row in CASES if row["id"] == "graph-missing-link")
    item = CATALOG[case["primitive_id"]]
    loader = AsyncMock(spec=PrimitiveCatalogLoader)
    loader.get_primitive.return_value = PrimitiveRecord(
        id=item["id"],
        version=item["version"],
        description=item["description"],
        modes=item["modes"],
        params_schema=item["paramsSchema"],
        updated_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    cheap = FakeLLMClient()
    result = await ConfigValidator(cheap, loader).check(
        MainPassDirective(ref="w1", kind="widget", intent="Show delivery", source_span="Delivery"),
        ValidConfig(primitive_id=item["id"], mode="steps", params=case["params"], primitive_version=1),
    )
    assert not result.ok
    assert any("link" in issue for issue in result.issues)
    assert not cheap.requests
