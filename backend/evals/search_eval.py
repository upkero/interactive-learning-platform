"""Compare the production widget search with and without reranking."""

import argparse
import asyncio
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.solver.main_pass import MainPassDirective

from .load_library import read_snapshot, snapshot_rows
from .metrics import SearchOutcome, search_metrics, share
from .report import metadata, write_report
from .usage import instrument

EVALS = Path(__file__).parent


@dataclass(frozen=True, slots=True)
class GoldIntent:
    intent_id: str
    chapter_id: str
    intent: str
    source_span: str
    gold: list[str]
    primitive_hint: str | None = None


def load_gold(path: Path, known_widgets: set[str], test_chapters: set[str]) -> list[GoldIntent]:
    items = [GoldIntent(**json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(items) < 150 or not 0.15 <= share(sum(not item.gold for item in items), len(items)) <= 0.30:
        raise ValueError("Gold needs at least 150 intents and 15-30% empty answers")
    if len({item.intent_id for item in items}) != len(items):
        raise ValueError("Duplicate intent IDs")
    for item in items:
        if not all(value.strip() for value in (item.intent_id, item.intent, item.source_span)):
            raise ValueError("Intent ID, text and source span are required")
        if item.chapter_id not in test_chapters or not isinstance(item.gold, list):
            raise ValueError(f"Invalid test chapter or gold for {item.intent_id}")
        if not {str(UUID(widget)) for widget in item.gold} <= known_widgets:
            raise ValueError(f"Unknown gold widget for {item.intent_id}")
    return items


async def run(args: argparse.Namespace) -> None:
    split = json.loads(args.split.read_text(encoding="utf-8"))
    snapshot = read_snapshot(args.snapshot)
    items = load_gold(args.dataset, {row["id"] for row in snapshot}, set(split["test"]))
    container = ApplicationContainer()
    try:
        (_, cheap), checked = instrument(
            container, cache=None if args.no_cache else EVALS / ".cache", prices_path=args.prices
        )
        async with container.session_factory() as session:
            if await snapshot_rows(session) != snapshot:
                raise ValueError("The active library differs from the evaluation snapshot")
        resolver = container.widget_resolver
        rows = []
        reranked = []
        errors = []
        for item in items:
            candidates = await container.widget_search.search(item.intent, k=5, primitive_hint=item.primitive_hint)
            ranked = tuple(str(candidate.widget_id) for candidate in candidates)
            gold = frozenset(str(UUID(widget)) for widget in item.gold)
            distance = candidates[0].distance if candidates else None
            rows.append((gold, ranked, distance))
            directive = MainPassDirective(item.intent_id, "widget", item.intent, item.source_span, item.primitive_hint)
            decision = await resolver.rerank(directive, candidates)
            chosen = str(decision.choice.widget_id) if decision.choice is not None else None
            order = (chosen, *(widget for widget in ranked if widget != chosen)) if chosen else ranked
            reranked.append(SearchOutcome(gold, order, chosen is None))
            if gold and (chosen is None or chosen not in gold):
                errors.append(
                    {
                        "intent_id": item.intent_id,
                        "gold": sorted(gold),
                        "top_5": order,
                        "choice": chosen,
                        "reason": decision.reason,
                    }
                )

        def vector_metrics(threshold: float) -> dict[str, Any]:
            return search_metrics(
                [
                    SearchOutcome(gold, ranked, distance is None or distance > threshold)
                    for gold, ranked, distance in rows
                ]
            )

        vector = vector_metrics(args.none_distance)
        rerank = search_metrics(reranked)
        cost = None if cheap.missing_usage else share(sum(cheap.costs.values()), len(items))
        sweep = {}
        if args.sweep:
            sweep = {f"{i / 100:.2f}": vector_metrics(i / 100) for i in range(20, 51, 5)}
        header = metadata(args.dataset, split["seed"], len(items), container)
        header.update(
            snapshot_sha256=hashlib.sha256(args.snapshot.read_bytes()).hexdigest(),
            split_sha256=hashlib.sha256(args.split.read_bytes()).hexdigest(),
            prices_checked=checked,
            none_distance=args.none_distance,
            search_max_distance=container.solver_settings.search_max_distance,
        )
        table = ["| Metric | Vectors | Rerank | Δ |", "| --- | ---: | ---: | ---: |"]
        table.extend(
            f"| {key} | {value:.4f} | {rerank[key]:.4f} | {rerank[key] - value:+.4f} |"
            for key, value in vector.items()
            if key != "n"
        )
        table.extend(["", f"Rerank cost per intent (USD): {cost}"])
        if sweep:
            table.extend(
                [
                    "",
                    "| Threshold | Recall@1 | Recall@5 | MRR | None rate | Precision | Recall |",
                    "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for threshold, values in sweep.items():
                table.append(
                    f"| {threshold} | "
                    + " | ".join(f"{value:.4f}" for key, value in values.items() if key != "n")
                    + " |"
                )
        write_report(
            "search",
            header,
            {
                "vector_only": vector,
                "vector_rerank": rerank,
                "sweep": sweep,
                "rerank_cost_per_intent_usd": cost,
                "missing_usage_calls": cheap.missing_usage,
                "errors": errors[:10],
            },
            args.out,
            table,
        )
    finally:
        await container.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=EVALS / "datasets/intents_gold.jsonl")
    parser.add_argument("--snapshot", type=Path, default=EVALS / "datasets/library_snapshot.jsonl")
    parser.add_argument("--split", type=Path, default=EVALS / "datasets/split.json")
    parser.add_argument("--prices", type=Path, default=EVALS / "prices.yaml")
    parser.add_argument("--out", type=Path, default=EVALS / "reports")
    parser.add_argument("--none-distance", type=float, default=0.35)
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.none_distance <= 2:
        parser.error("--none-distance must be in [0, 2]")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
