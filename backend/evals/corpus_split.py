"""Write a seeded, stratified split of the versioned story 3.1 corpus."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from random import Random
from typing import Any

import yaml


def split_chapters(chapters: list[dict[str, Any]], seed: int) -> dict[str, list[str]]:
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for chapter in chapters:
        groups[chapter["discipline"], chapter["lang"]].append(chapter["id"])
    random = Random(seed)
    train: list[str] = []
    test: list[str] = []
    for _, ids in sorted(groups.items()):
        ids.sort()
        random.shuffle(ids)
        half = len(ids) // 2
        train.extend(ids[:half])
        test.extend(ids[half : 2 * half])
        if len(ids) % 2:
            (train if len(train) <= len(test) else test).append(ids[-1])
    return {"train": sorted(train), "test": sorted(test)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).parent / "corpus/manifest.yaml")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    contents = args.manifest.read_bytes()
    split = split_chapters(yaml.safe_load(contents)["chapters"], args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {
                "seed": args.seed,
                "manifest_sha256": hashlib.sha256(contents).hexdigest(),
                **split,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
