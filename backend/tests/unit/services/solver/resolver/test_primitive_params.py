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
from src.app.services.solver.resolver.primitive_params import constraint_spec_issues, validate_primitive_params
from tests.support.fakes.llm.llm_client import FakeLLMClient

pytestmark = pytest.mark.unit


BACKEND = Path(__file__).resolve().parents[5]
CATALOG = {row["id"]: row for row in json.loads((BACKEND / "resources/catalog.json").read_text())["primitives"]}
CASES = json.loads((BACKEND / "tests/support/fixtures/primitives/semantic_cases.json").read_text())["cases"]
UNIQUE_CASES = json.loads((BACKEND / "tests/support/fixtures/primitives/unique_cases.json").read_text())["cases"]


@pytest.mark.parametrize("case", UNIQUE_CASES, ids=lambda row: row["id"])
@pytest.mark.parametrize("fields", [None, ["id"], ["id", "group"]])
def test_shared_json_scalar_uniqueness(case: dict[str, Any], fields: list[str] | None) -> None:
    xs = [{"id": value, "group": "same"} for value in case["values"]] if fields else case["values"]
    rule = {"kind": "unique", "array": "xs", **({"fields": fields} if fields else {})}
    schema = {"x-grasp-constraints": {"version": 1, "rules": [rule]}}
    assert (not validate_primitive_params(schema, {"xs": xs})) == case["valid"]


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


SPEC_CASES = json.loads((BACKEND / "tests/support/fixtures/primitives/constraint_specs.json").read_text())["cases"]


@pytest.mark.parametrize("case", SPEC_CASES, ids=[row["id"] for row in SPEC_CASES])
def test_shared_constraint_rule_grammar(case: dict[str, Any]) -> None:
    issues = constraint_spec_issues(case["spec"])
    assert (not issues) == case["valid"]
    if "path" in case:
        assert any(issue.startswith(case["path"]) for issue in issues)


@pytest.mark.parametrize("case", [row for row in SPEC_CASES if not row["valid"]], ids=lambda row: row["id"])
async def test_catalog_load_rejects_malformed_rule_with_location(tmp_path: Path, case: dict[str, Any]) -> None:
    from src.app.seed.primitives_seed import load_catalog

    item = next(iter(CATALOG.values()))
    path = tmp_path / "catalog.json"
    path.write_text(
        json.dumps(
            {
                "catalogVersion": 1,
                "primitives": [{**item, "paramsSchema": {"type": "object", "x-grasp-constraints": case["spec"]}}],
            }
        )
    )
    with pytest.raises(ValueError, match=r"primitives\.0\.paramsSchema.*x-grasp-constraints"):
        await load_catalog(path)


COMPARISON_CASES = json.loads((BACKEND / "tests/support/fixtures/primitives/comparison_cases.json").read_text())[
    "cases"
]


@pytest.mark.parametrize("case", COMPARISON_CASES, ids=lambda row: row["id"])
def test_shared_json_comparison(case: dict[str, Any]) -> None:
    schema = {"type": "object", "x-grasp-constraints": {"version": 1, "rules": [case["rule"]]}}
    assert validate_primitive_params(schema, case["params"]) == case["issues"]
