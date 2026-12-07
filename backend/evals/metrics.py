"""Pure aggregation for solver evaluations."""

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any

from evals.decision_events import DecisionEvent, JudgeEvent, PartSummaryEvent, QuizEvent, ResolverEvent, UsageByModel
from evals.usage_recording import costs_by_purpose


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


def decision_metrics(events: Sequence[DecisionEvent]) -> dict[str, Any]:
    attempts: dict[str, list[int]] = {}
    quizzes: Counter[str] = Counter()
    drops: dict[str, Counter[str]] = defaultdict(Counter)
    decisions = dict.fromkeys(("reused", "configured", "generated", "fallback"), 0)
    for row in events:
        if isinstance(row, JudgeEvent):
            accepted = attempts.setdefault(row.synthesis_id, [])
            if row.accepted:
                accepted.append(row.attempt)
        elif isinstance(row, QuizEvent):
            quizzes[row.type] += 1
            if row.status == "dropped":
                drops[row.type][row.drop_reason or "unspecified"] += 1
        elif isinstance(row, ResolverEvent):
            decisions[row.decision] += 1
    return {
        "judge": {
            "syntheses_with_verdict": len(attempts),
            "accepted_first": (
                share(sum(1 in values for values in attempts.values()), len(attempts)) if attempts else None
            ),
            "accepted_by_three": (
                share(sum(any(n <= 3 for n in values) for values in attempts.values()), len(attempts))
                if attempts
                else None
            ),
        },
        "quiz": {
            kind: {
                "directives": n,
                "dropped": drops[kind].total(),
                "dropped_rate": share(drops[kind].total(), n),
                "drop_reasons": dict(sorted(drops[kind].items())),
            }
            for kind, n in sorted(quizzes.items())
        },
        "resolver": decisions,
        "resolver_share": {key: share(count, sum(decisions.values())) for key, count in decisions.items()},
    }


@dataclass(frozen=True, slots=True)
class PendingMetrics:
    initially_pending: int
    ready: int
    fallback: int
    remaining: int
    seconds: float
    usage_by_model: UsageByModel

    @property
    def finalized(self) -> int:
        return self.ready + self.fallback


def merge_usage(*sources: UsageByModel) -> UsageByModel:
    result: UsageByModel = {}
    for usage in sources:
        for purpose, models in usage.items():
            for model, tokens in models.items():
                target = result.setdefault(purpose, {}).setdefault(model, {})
                for kind, count in tokens.items():
                    target[kind] = target.get(kind, 0) + count
    return result


def summarize_parts(
    events: Sequence[DecisionEvent], prices: dict[str, Any], pending: dict[str, PendingMetrics]
) -> dict[str, Any]:
    summaries = [row for row in events if isinstance(row, PartSummaryEvent)]
    stage_duration: dict[str, list[float]] = defaultdict(list)
    part_cost = []
    stage_cost: dict[str, list[float]] = defaultdict(list)
    parts = []
    for row in summaries:
        deferred = pending.get(row.part_id)
        usage = merge_usage(row.usage_by_model, deferred.usage_by_model) if deferred else row.usage_by_model
        stages = dict(row.stage_durations)
        if deferred is not None:
            stages["finish_pending_widgets"] = deferred.seconds
        for name, duration in stages.items():
            stage_duration[name].append(duration)
        by_purpose = costs_by_purpose(usage, prices)
        by_stage = dict.fromkeys(("main_pass", "resolver", "synthesis", "quiz"), 0.0)
        for purpose, cost in by_purpose.items():
            match purpose:
                case "main_pass":
                    stage = "main_pass"
                case "codegen" | "judge" | "describe" | "vision":
                    stage = "synthesis"
                case "quiz_gen" | "quiz_verify":
                    stage = "quiz"
                case _:
                    stage = "resolver"
            by_stage[stage] += cost
        total = sum(by_stage.values())
        part_cost.append(total)
        for stage, cost in by_stage.items():
            stage_cost[stage].append(cost)
        parts.append(
            {
                "part": row.part_id,
                "time_to_publish_s": row.duration_s,
                "duration_s": row.duration_s + (deferred.seconds if deferred else 0.0),
                "initially_pending_widgets": deferred.initially_pending if deferred else 0,
                "finalized_pending_widgets": deferred.finalized if deferred else 0,
                "ready_pending_widgets": deferred.ready if deferred else 0,
                "fallback_pending_widgets": deferred.fallback if deferred else 0,
                "remaining_pending_widgets": deferred.remaining if deferred else 0,
                "cost_usd": total,
                "cost_by_stage_usd": by_stage,
                "usage_by_model": usage,
                "stage_durations_s": stages,
            }
        )
    return {
        **decision_metrics(events),
        "duration_s": distribution(
            [row.duration_s + (pending[row.part_id].seconds if row.part_id in pending else 0.0) for row in summaries]
        ),
        "time_to_publish_s": distribution([row.duration_s for row in summaries]),
        "pending_widgets": {
            "initially_pending": sum(result.initially_pending for result in pending.values()),
            "finalized": sum(result.finalized for result in pending.values()),
            "ready": sum(result.ready for result in pending.values()),
            "fallback": sum(result.fallback for result in pending.values()),
            "remaining": sum(result.remaining for result in pending.values()),
        },
        "stage_duration_s": {stage: distribution(values) for stage, values in stage_duration.items()},
        "cost_usd": distribution(part_cost),
        "stage_cost_usd": {stage: distribution(values) for stage, values in stage_cost.items()},
        "stage_share_of_total_cost": {
            stage: sum(values) / sum(part_cost) if sum(part_cost) else 0.0 for stage, values in stage_cost.items()
        },
        "parts": parts,
    }
