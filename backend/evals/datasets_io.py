"""Shared versioned JSONL formats and the deterministic corpus split."""

import json
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from random import Random
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from evals.coverage import read_manifest

ROOT = Path(__file__).parent
DATASETS = ROOT / "datasets"
MANIFEST = ROOT / "corpus" / "manifest.yaml"
SNAPSHOT = DATASETS / "library_snapshot.jsonl"
GOLD = DATASETS / "intents_gold.jsonl"


class GoldIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent_id: str = Field(min_length=1)
    chapter_id: str = Field(min_length=1)
    intent: str = Field(min_length=1)
    source_span: str = Field(min_length=1)
    primitive_hint: str | None = None
    gold: list[UUID]
    disputed: bool = False
    reviewed: bool = False


def split_chapters(manifest: Path, seed: int) -> dict[str, list[str]]:
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for chapter in read_manifest(manifest).chapters:
        groups[chapter.discipline, chapter.lang].append(chapter.id)
    rng = Random(seed)
    train: list[str] = []
    test: list[str] = []
    for _, ids in sorted(groups.items()):
        ids.sort()
        rng.shuffle(ids)
        first, second = (train, test) if len(train) <= len(test) else (test, train)
        first.extend(ids[::2])
        second.extend(ids[1::2])
    return {"train": sorted(train), "test": sorted(test)}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")


def load_gold(
    path: Path, test_chapters: list[str], widget_ids: set[UUID], *, snapshot_hash: str, manifest_hash: str, seed: int
) -> list[GoldIntent]:
    header, *rows = read_jsonl(path)
    if header.get("provenance") != "main_pass" or header.get("snapshot_sha256") != snapshot_hash:
        raise ValueError("Gold data must identify the MainPass source and the exact library snapshot SHA-256.")
    if header.get("dataset_sha256") != manifest_hash or header.get("seed") != seed:
        raise ValueError("Gold data must match the manifest hash and split seed used for MainPass.")
    result = [GoldIntent.model_validate(row) for row in rows]
    if len(result) < 150 or not 0.15 <= sum(not row.gold for row in result) / len(result) <= 0.30:
        raise ValueError("Gold requires at least 150 held-out intents and 15-30% explicit empty labels.")
    if len({row.intent_id for row in result}) != len(result):
        raise ValueError("Intent IDs must be unique.")
    for row in result:
        if (
            row.chapter_id not in test_chapters
            or not set(row.gold) <= widget_ids
            or len(set(row.gold)) != len(row.gold)
        ):
            raise ValueError(f"{row.intent_id}: invalid test chapter or gold widget IDs.")
    disputed = [row for row in result if row.disputed]
    if len(disputed) / len(result) > 0.10 and not all(row.reviewed for row in disputed):
        raise ValueError("Disputed labels need Frontend/Visualization review when they exceed 10%.")
    return result
