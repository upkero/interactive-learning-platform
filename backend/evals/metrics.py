"""Pure aggregations for solver evaluation."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil
from statistics import median
from typing import Any


def share(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


@dataclass(frozen=True, slots=True)
class SearchOutcome:
    gold: frozenset[str]
    ranked: tuple[str, ...]
    said_none: bool


def search_metrics(outcomes: Sequence[SearchOutcome]) -> dict[str, int | float]:
    positives = [row for row in outcomes if row.gold]
    ranks = [
        next((i for i, widget in enumerate(row.ranked[:5], 1) if widget in row.gold), 0) if not row.said_none else 0
        for row in positives
    ]
    abstentions = [row for row in outcomes if row.said_none]
    true_none = sum(not row.gold for row in abstentions)
    return {
        "recall_at_1": share(ranks.count(1), len(positives)),
        "recall_at_5": share(sum(rank > 0 for rank in ranks), len(positives)),
        "mrr": share(sum(1 / rank for rank in ranks if rank), len(positives)),
        "none_rate": share(len(abstentions), len(outcomes)),
        "none_precision": share(true_none, len(abstentions)),
        "none_recall": share(true_none, len(outcomes) - len(positives)),
        "n": len(outcomes),
    }


def distribution(values: Sequence[float]) -> dict[str, float | None]:
    ordered = sorted(values)
    if not ordered:
        return {"median": None, "p90": None}
    return {"median": median(ordered), "p90": ordered[ceil(0.9 * len(ordered)) - 1]}


def decision_metrics(events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    attempts: dict[tuple[str, str], list[int]] = {}
    generated: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    decisions: Counter[str] = Counter()
    for event in events:
        match event["event"]:
            case "judge.verdict":
                key = event["part_id"], event["widget_ref"]
                accepted = attempts.setdefault(key, [])
                if event["accepted"]:
                    accepted.append(event["attempt"])
            case "quiz.check":
                generated[event["type"]] += 1
                if event["outcome"] == "dropped":
                    dropped[event["type"]] += 1
            case "resolver.decision":
                decisions[event["decision"]] += 1
    return {
        "judge": {
            "syntheses_with_attempts": len(attempts),
            "accepted_first": share(sum(1 in values for values in attempts.values()), len(attempts)),
            "accepted_within_3": share(sum(any(n <= 3 for n in values) for values in attempts.values()), len(attempts)),
        },
        "quiz": {
            kind: {"generated": count, "dropped": dropped[kind], "rate": share(dropped[kind], count)}
            for kind, count in sorted(generated.items())
        },
        "resolver": {kind: decisions[kind] for kind in ("reused", "configured", "generated", "fallback")},
    }
