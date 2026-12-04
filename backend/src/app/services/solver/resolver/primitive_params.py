"""JSON Schema and portable catalog cross-field constraints, before model calls.

The x-grasp-constraints keyword is data interpreted by both runtimes. JSON
Schema alone cannot express references to arbitrary ids in a sibling array.
"""

import json
import math
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

_SPEC_SCHEMA = json.loads(
    (Path(__file__).resolve().parents[5] / "resources/primitive-constraints-v1.schema.json").read_text()
)


def _scalar_key(value: Any) -> tuple[str, Any]:
    """JSON numbers compare numerically, independently of JSON booleans."""
    if value is None:
        return ("null", None)
    if isinstance(value, bool):
        return ("boolean", value)
    if isinstance(value, (int, float)):
        return ("number", value)
    if isinstance(value, str):
        return ("string", value)
    raise TypeError("unique requires JSON scalars or scalar key fields")


def constraint_spec_issues(spec: Any) -> list[str]:
    """Validate the published v1 rule grammar before evaluating any rules."""
    return [
        f"x-grasp-constraints{'.' if error.path else ''}{'.'.join(map(str, error.path))}: {error.message}"
        for error in Draft202012Validator(_SPEC_SCHEMA).iter_errors(spec)
    ]


def validate_primitive_params(schema: dict[str, Any], params: dict[str, Any]) -> list[str]:
    issues = [
        f"{'.'.join(map(str, error.path)) or 'params'}: {error.message}"
        for error in Draft202012Validator(schema).iter_errors(params)
    ]

    def finite(value: Any, path: str) -> None:
        if isinstance(value, float) and not math.isfinite(value):
            issues.append(f"{path}: number must be finite")
        elif isinstance(value, dict):
            for key, child in value.items():
                finite(child, f"{path}.{key}")
        elif isinstance(value, list):
            for i, child in enumerate(value):
                finite(child, f"{path}.{i}")

    finite(params, "params")
    spec = schema.get("x-grasp-constraints")
    if issues or "x-grasp-constraints" not in schema:
        return issues
    if not isinstance(spec, dict):
        return ["x-grasp-constraints: expected object"]
    malformed = constraint_spec_issues(spec)
    if malformed:
        return malformed
    data = {**spec.get("defaults", {}), **params}

    def rows(path: str | None) -> list[Any]:
        return data.get(path, []) if path else [data]

    def field(row: Any, key: str | None) -> Any:
        return row.get(key) if key else row

    def pair(item: Any, fields: list[str]) -> tuple[Any, ...]:
        return tuple(sorted(field(item, key) for key in fields))

    for rule_index, rule in enumerate(spec["rules"]):
        when = rule.get("when")
        if when and data.get(when["field"]) != when["equals"]:
            continue
        try:
            items = rows(rule.get("array"))
            fields = rule.get("fields", [])
            at = rule.get("array", "params")
            kind = rule["kind"]
            if kind == "unique":
                keys = [
                    tuple(_scalar_key(field(item, key)) for key in fields) if fields else _scalar_key(item)
                    for item in items
                ]
                if len(set(keys)) != len(keys):
                    issues.append(f"{at}: values must be unique")
            elif kind == "references":
                targets = {field(item, rule.get("targetKey")) for item in rows(rule["target"])}
                for i, item in enumerate(items):
                    for key in fields:
                        if field(item, key) not in targets:
                            issues.append(f"{at}.{i}.{key}: unknown reference")
            elif kind == "distinct":
                for i, item in enumerate(items):
                    if field(item, fields[0]) == field(item, fields[1]):
                        issues.append(f"{at}.{i}: endpoints must differ")
            elif kind == "linked":
                links = {pair(item, fields) for item in rows(rule["target"])}
                for i, item in enumerate(items):
                    if pair(item, fields) not in links:
                        issues.append(f"{at}.{i}: message needs a link")
            elif kind == "less":
                for i, item in enumerate(items):
                    if not field(item, rule["lower"]) < field(item, rule["upper"]):
                        issues.append(f"{at}.{i}: {rule['lower']} must be less than {rule['upper']}")
            elif kind == "range":
                for i, item in enumerate(items):
                    if not data[rule["lower"]] <= field(item, fields[0]) <= data[rule["upper"]]:
                        issues.append(f"{at}.{i}: point is outside the domain")
            elif kind == "forbidden":
                for i, item in enumerate(items):
                    if field(item, fields[0]) in rule["values"]:
                        issues.append(f"{at}.{i}: reserved identifier")
            elif kind == "flag":
                for i, item in enumerate(items):
                    condition = field(item, fields[0])
                    actual = field(item, fields[1])
                    if condition is not None and (False if actual is None else actual) != (condition in rule["values"]):
                        issues.append(f"{at}.{i}: outcome contradicts the stated condition")
            else:
                issues.append(f"{at}: unsupported constraint")
        except (KeyError, TypeError, AttributeError):
            issues.append(f"x-grasp-constraints.rules.{rule_index}: incompatible parameter shape")
    return issues
