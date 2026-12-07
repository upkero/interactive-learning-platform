"""Compare vector-only search with the production reranker on held-out intents."""

import argparse
import asyncio
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random
from typing import Any

from evals.corpus_split import split_chapters
from evals.datasets_io import GOLD, MANIFEST, ROOT, SNAPSHOT, load_gold
from evals.load_library import read_snapshot, require_eval_database, verify_loaded
from evals.metrics import SearchOutcome, search_metrics
from evals.report import digest, metadata, table, write_report
from evals.runtime import EvalContainer
from evals.usage_recording import costs_by_purpose, load_prices
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.observability.usage_tracker import UsageTracker, bind_usage_tracker


@dataclass(frozen=True, slots=True)
class SearchCase:
    intent_id: str
    intent: str
    gold: frozenset[str]
    candidates: tuple[str, ...]
    distances: tuple[float, ...]
    choice: str | None
    reason: str

    def vector(self, threshold: float) -> SearchOutcome:
        # The threshold gates the production first choice, including the hint's priority.
        return SearchOutcome(
            self.intent_id, self.gold, self.candidates, not self.distances or self.distances[0] > threshold
        )

    def reranked(self) -> SearchOutcome:
        choice = self.choice
        ids = (choice, *(item for item in self.candidates if item != choice)) if choice else self.candidates
        return SearchOutcome(self.intent_id, self.gold, ids, choice is None)


def sweep_thresholds(search_max_distance: float) -> tuple[float, ...]:
    return tuple(value / 100 for value in range(20, 51, 5) if value / 100 <= search_max_distance)


def worst_errors(cases: list[SearchCase], outcomes: list[SearchOutcome]) -> list[dict[str, Any]]:
    errors: list[tuple[int, str, dict[str, Any]]] = []
    for case, outcome in zip(cases, outcomes, strict=True):
        rank = outcome.first_gold_rank()
        if (case.gold and rank != 1) or (not case.gold and not outcome.said_none):
            details = {
                **asdict(case),
                "gold": sorted(case.gold),
                "ranking": outcome.ranked,
                "said_none": outcome.said_none,
                "first_gold_rank": rank,
            }
            errors.append((rank if rank is not None else 6, case.intent_id, details))
    return [detail for _, _, detail in sorted(errors, key=lambda row: (-row[0], row[1]))[:10]]


async def run(args: argparse.Namespace) -> None:
    require_eval_database()
    container = EvalContainer(cache=args.cache, no_cache=args.no_cache)
    try:
        snapshot = read_snapshot(container, args.snapshot)
        snapshot_hash = digest(args.snapshot)
        split = split_chapters(args.manifest, args.seed)
        items = load_gold(
            args.dataset,
            split["test"],
            {row.id for row in snapshot},
            snapshot_hash=snapshot_hash,
            manifest_hash=digest(args.manifest),
            seed=args.seed,
        )
        await verify_loaded(container, snapshot)
        Random(args.seed).shuffle(items)
        prices = load_prices(args.prices)
        tracker = UsageTracker(document_id="search-eval", part_id="search-eval")
        cases = []
        with bind_usage_tracker(tracker):
            for row in items:
                candidates = await container.widget_search.search(row.intent, k=5, primitive_hint=row.primitive_hint)
                directive = MainPassDirective(
                    ref="w1",
                    kind="widget",
                    intent=row.intent,
                    source_span=row.source_span,
                    primitive_hint=row.primitive_hint,
                )
                decision = await container.widget_resolver.rerank(directive, candidates)
                cases.append(
                    SearchCase(
                        row.intent_id,
                        row.intent,
                        frozenset(map(str, row.gold)),
                        tuple(str(item.widget_id) for item in candidates),
                        tuple(item.distance for item in candidates),
                        str(decision.candidate.widget_id) if decision and decision.candidate else None,
                        decision.reason if decision else "No candidates",
                    )
                )
        if container.cheap_llm.calls_without_usage:
            raise ValueError("The provider omitted usage for one or more rerank calls.")
        search_max_distance = container.solver_settings.search_max_distance
        thresholds = sweep_thresholds(search_max_distance) if args.sweep else ()
        vector = [row.vector(args.none_distance) for row in cases]
        reranked = [row.reranked() for row in cases]
        a, b = search_metrics(vector), search_metrics(reranked)
        cost = sum(costs_by_purpose(tracker.summary().usage_by_model, prices).values()) / len(items)
        sweep = [
            {"none_distance": threshold, **search_metrics([row.vector(threshold) for row in cases])}
            for threshold in thresholds
        ]
        header = metadata(container, args.dataset, args.seed, len(items))
        header.update(
            snapshot_sha256=snapshot_hash,
            manifest_sha256=digest(args.manifest),
            prices_sha256=digest(args.prices),
            none_distance=args.none_distance,
            search_max_distance=search_max_distance,
            sweep_thresholds=list(thresholds),
            failed_calls_without_usage=container.cheap_llm.failed_calls_without_usage,
            cancelled_llm_calls=container.cheap_llm.cancelled_llm_calls,
            cost_measurement_complete=container.cheap_llm.failed_calls_without_usage == 0,
        )
        errors_by_variant = {"vector_only": worst_errors(cases, vector), "vector_rerank": worst_errors(cases, reranked)}
        data = {
            "vector_only": {**a, "rerank_cost_per_intent_usd": 0.0},
            "vector_rerank": {**b, "rerank_cost_per_intent_usd": cost},
            "sweep": sweep,
            "worst_errors": errors_by_variant,
        }
        sections = [
            table(
                ["Metric", "Vector only", "Vector + rerank", "Δ"],
                [[key, f"{a[key]:.4f}", f"{b[key]:.4f}", f"{b[key] - a[key]:+.4f}"] for key in a],
            ),
            f"Rerank cost per intent: USD {cost:.6f}.",
            *(
                ["Rerank cost is a lower bound: some failed calls have unknown usage."]
                if container.cheap_llm.failed_calls_without_usage
                else []
            ),
            f"Production maximum distance: {search_max_distance:.4f}. "
            f"Sweep thresholds: {', '.join(f'{value:.2f}' for value in thresholds) or 'none'}.",
        ]
        for name, errors in errors_by_variant.items():
            if errors:
                sections.append(
                    f"## Worst errors · {name}\n\n"
                    + table(
                        ["Intent", "Gold IDs", "Top-5", "Said none", "Rank", "Rerank reason"],
                        [
                            [
                                row["intent_id"],
                                ", ".join(row["gold"]),
                                ", ".join(row["ranking"]),
                                row["said_none"],
                                row["first_gold_rank"],
                                row["reason"],
                            ]
                            for row in errors
                        ],
                    )
                )
        if sweep:
            sections.append(table(list(sweep[0]), [[f"{value:.4f}" for value in row.values()] for row in sweep]))
        print(write_report("search", args.out, header, data, sections))
    finally:
        await container.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=GOLD)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--prices", type=Path, default=ROOT / "prices.yaml")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache")
    parser.add_argument("--out", type=Path, default=ROOT / "reports")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--none-distance", type=float, default=0.35)
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.none_distance <= 2:
        parser.error("--none-distance must be within [0, 2]")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
