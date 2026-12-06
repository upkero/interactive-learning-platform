"""Pure aggregation for solver evaluations."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any


def share(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


@dataclass(frozen=True, slots=True)
class SearchOutcome:
    intent_id: str
    gold: frozenset[str]
    ranked: tuple[str, ...]
    said_none: bool

    def first_gold_rank(self) -> int | None:
        if self.said_none:
            return None
        return next((rank for rank, widget in enumerate(self.ranked[:5], 1) if widget in self.gold), None)


def search_metrics(outcomes: Sequence[SearchOutcome]) -> dict[str, int | float]:
    positives = [row for row in outcomes if row.gold]
    ranks = [row.first_gold_rank() for row in positives]
    abstentions = [row for row in outcomes if row.said_none]
    correct_none = sum(not row.gold for row in abstentions)
    return {
        "n": len(outcomes),
        "with_gold": len(positives),
        "recall_at_1": share(ranks.count(1), len(positives)),
        "recall_at_5": share(len(ranks) - ranks.count(None), len(positives)),
        "mrr": sum(1 / rank for rank in ranks if rank is not None) / len(ranks) if ranks else 0.0,
        "none_rate": share(len(abstentions), len(outcomes)),
        "none_precision": share(correct_none, len(abstentions)),
        "none_recall": share(correct_none, len(outcomes) - len(positives)),
    }


def distribution(values: Sequence[float]) -> dict[str, int | float | None]:
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median": median(ordered) if ordered else None,
        "p90": ordered[math.ceil(0.9 * len(ordered)) - 1] if ordered else None,
    }


def decision_metrics(events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    attempts: dict[tuple[str, str], list[int]] = {}
    quizzes: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    decisions = dict.fromkeys(("reused", "configured", "generated", "fallback"), 0)
    for row in events:
        match row["event"]:
            case "judge.verdict":
                accepted = attempts.setdefault((row["part_id"], row["widget_ref"]), [])
                if row["accepted"]:
                    accepted.append(row["attempt"])
            case "quiz.check":
                quizzes[row["type"]] += 1
                dropped[row["type"]] += int(row["outcome"] == "dropped")
            case "resolver.decision":
                decisions[row["decision"]] += 1
    return {
        "judge": {
            "syntheses_with_verdict": len(attempts),
            "accepted_first": share(sum(1 in values for values in attempts.values()), len(attempts)),
            "accepted_by_three": share(sum(any(n <= 3 for n in values) for values in attempts.values()), len(attempts)),
        },
        "quiz": {
            kind: {"generated": n, "dropped": dropped[kind], "dropped_rate": share(dropped[kind], n)}
            for kind, n in sorted(quizzes.items())
        },
        "resolver": decisions,
        "resolver_share": {key: share(count, sum(decisions.values())) for key, count in decisions.items()},
    }
