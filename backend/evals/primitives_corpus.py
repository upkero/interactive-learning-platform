"""Select three reviewed MainPass intents per published primitive, without API calls.

Input JSONL follows research 3.1: a header with model, prompt_sha and provenance,
then intent_id/chapter_id/intent/source_span records. Labels are the reviewed CSV
with intent_id,candidate,fit columns. Hypotheses never count as live corpus data.
"""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
CATALOG = BACKEND / "resources/catalog.json"


def primitive_ids() -> set[str]:
    return {entry["id"] for entry in json.loads(CATALOG.read_text())["primitives"]}


def require_text(record: dict[str, Any], key: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing non-empty {key}")
    return value


def normalize_params_hint(value: Any) -> str | None:
    """3.1.2 exports objects; MainPassDirective and resolver prompts consume text."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    raise ValueError("params_hint must be an object, string or null")


def build_cases(intents: Path, labels: Path) -> dict[str, Any]:
    records = [json.loads(line) for line in intents.read_text().splitlines() if line.strip()]
    if not records or not all(isinstance(record, dict) for record in records):
        raise ValueError("Expected a JSONL header followed by MainPass intent objects")
    header, *rows = records
    if header.get("provenance", "main_pass") != "main_pass" or "intent_id" in header:
        raise ValueError("A main_pass provenance header is required; hypothetical data is not accepted")
    model = require_text(header, "model")
    prompt_sha = require_text(header, "prompt_sha")
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.get("provenance", "main_pass") != "main_pass":
            raise ValueError("Hypothetical or mixed-provenance rows are not accepted")
        intent_id = require_text(row, "intent_id")
        for field in ("chapter_id", "intent", "source_span"):
            require_text(row, field)
        if intent_id in by_id:
            raise ValueError(f"Duplicate intent_id: {intent_id}")
        row["params_hint"] = normalize_params_hint(row.get("params_hint"))
        by_id[intent_id] = row
    published = primitive_ids()
    candidates: dict[str, list[dict[str, Any]]] = {key: [] for key in published}
    seen: set[str] = set()
    with labels.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"intent_id", "candidate", "fit"}.issubset(reader.fieldnames or []):
            raise ValueError("Labels need intent_id,candidate,fit columns")
        for label in reader:
            intent_id = label["intent_id"]
            if intent_id in seen or intent_id not in by_id:
                raise ValueError(f"Duplicate or unknown label intent_id: {intent_id}")
            seen.add(intent_id)
            candidate = label["candidate"]
            if label["fit"] == "full" and candidate in published:
                row = by_id[intent_id]
                mode = row.get("mode_hint")
                if mode is not None and mode not in ("watch", "steps", "predict"):
                    raise ValueError(f"Unsupported mode_hint: {intent_id}")
                if candidate == "param-plot" and mode == "steps":
                    raise ValueError(f"param-plot does not support steps: {intent_id}")
                candidates[candidate].append(
                    {
                        "id": intent_id,
                        "chapter_id": row["chapter_id"],
                        "primitive_id": candidate,
                        "intent": row["intent"],
                        "source_span": row["source_span"],
                        "mode": mode,
                        "params_hint": row.get("params_hint"),
                    }
                )
    shortages = {key: len(rows) for key, rows in sorted(candidates.items()) if len(rows) < 3}
    if shortages:
        raise ValueError(f"Need three reviewed full-fit intents per primitive; available: {shortages}")
    return {
        "provenance": "main_pass",
        "source": {
            "model": model,
            "prompt_sha": prompt_sha,
            "intents_sha256": hashlib.sha256(intents.read_bytes()).hexdigest(),
            "labels_sha256": hashlib.sha256(labels.read_bytes()).hexdigest(),
        },
        "cases": [row for key in sorted(candidates) for row in sorted(candidates[key], key=lambda row: row["id"])[:3]],
    }


def load_cases(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text())
    if payload.get("provenance") != "main_pass":
        raise ValueError("Corpus acceptance requires main_pass provenance")
    for key in ("model", "prompt_sha", "intents_sha256", "labels_sha256"):
        require_text(payload.get("source", {}), key)
    cases: list[dict[str, Any]] = payload["cases"]
    counts = Counter(case["primitive_id"] for case in cases)
    if counts != Counter({key: 3 for key in primitive_ids()}):
        raise ValueError("Corpus acceptance needs exactly three cases per published primitive")
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Corpus acceptance ids must be unique")
    for case in cases:
        for key in ("id", "chapter_id", "intent", "source_span"):
            require_text(case, key)
        case["params_hint"] = normalize_params_hint(case.get("params_hint"))
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intents", required=True, type=Path)
    parser.add_argument("--labels", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        payload = build_cases(args.intents, args.labels)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(f"Prepared {len(payload['cases'])} corpus cases: {args.output}")


if __name__ == "__main__":
    main()
