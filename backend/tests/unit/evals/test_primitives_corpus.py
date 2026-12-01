"""Corpus acceptance must never silently use authored or insufficient inputs."""

import csv
import json
from pathlib import Path

import pytest

from evals.primitives_corpus import build_cases, load_cases, primitive_ids


def inputs(root: Path) -> tuple[Path, Path, list[dict[str, str]]]:
    rows = [
        {
            "intent_id": f"{key}-{i}",
            "chapter_id": "chapter-1",
            "intent": f"Verbatim source intent {key} {i}",
            "source_span": "A source quotation",
        }
        for key in sorted(primitive_ids())
        for i in range(3)
    ]
    intents, labels = root / "intents.jsonl", root / "labels.csv"
    header = {"provenance": "main_pass", "model": "offline-test", "prompt_sha": "test-hash"}
    intents.write_text("\n".join(json.dumps(row) for row in [header, *rows]))
    with labels.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["intent_id", "candidate", "fit"])
        writer.writerows((row["intent_id"], row["intent_id"].rsplit("-", 1)[0], "full") for row in rows)
    return intents, labels, rows


def test_preserves_reviewed_intents_and_requires_full_six_family_coverage(tmp_path: Path) -> None:
    intents, labels, rows = inputs(tmp_path)
    payload = build_cases(intents, labels)
    output = tmp_path / "cases.json"
    output.write_text(json.dumps(payload))
    cases = load_cases(output)
    assert len(cases) == 18
    assert [case["intent"] for case in cases] == [row["intent"] for row in rows]
    assert all("primitive_hint" not in case for case in cases)
    labels.write_text(labels.read_text().replace("param-plot,full", "param-plot,extend"))
    with pytest.raises(ValueError, match=r"param-plot.*0"):
        build_cases(intents, labels)


@pytest.mark.parametrize("change", ["hypothetical-header", "hypothetical-row", "duplicate", "missing-source"])
def test_rejects_misleading_provenance_and_invalid_records(tmp_path: Path, change: str) -> None:
    intents, labels, _ = inputs(tmp_path)
    rows = [json.loads(line) for line in intents.read_text().splitlines()]
    if change == "hypothetical-header":
        rows[0]["provenance"] = "hypothetical"
    elif change == "hypothetical-row":
        rows[1]["provenance"] = "hypothetical"
    elif change == "duplicate":
        rows.append(rows[1])
    else:
        del rows[1]["source_span"]
    intents.write_text("\n".join(json.dumps(row) for row in rows))
    with pytest.raises(ValueError):
        build_cases(intents, labels)


def test_loaded_cases_cannot_drop_a_family_or_relabel_hypotheses(tmp_path: Path) -> None:
    intents, labels, _ = inputs(tmp_path)
    payload = build_cases(intents, labels)
    output = tmp_path / "cases.json"
    payload["cases"].pop()
    output.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="exactly three"):
        load_cases(output)
    payload["provenance"] = "hypothetical"
    output.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="main_pass provenance"):
        load_cases(output)
