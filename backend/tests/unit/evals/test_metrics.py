"""Hand-calculated SCRUM-141 examples."""

import pytest

from evals.corpus_split import split_chapters
from evals.coverage import read_manifest
from evals.datasets_io import MANIFEST
from evals.decision_events import DecisionEvent, JudgeEvent, PartSummaryEvent, QuizEvent, ResolverEvent
from evals.metrics import PendingMetrics, SearchOutcome, decision_metrics, distribution, search_metrics, summarize_parts
from evals.search_eval import SearchCase, worst_errors

pytestmark = pytest.mark.unit


def test_search_metrics_use_distinct_denominators() -> None:
    outcomes = [
        SearchOutcome("a", frozenset({"w1"}), ("w1",), False),
        SearchOutcome("b", frozenset({"w2"}), ("w1", "w2"), False),
        SearchOutcome("c", frozenset({"w3"}), ("w3",), True),
        SearchOutcome("d", frozenset(), ("w4",), True),
        SearchOutcome("e", frozenset(), ("w4",), False),
    ]
    assert search_metrics(outcomes) == {
        "n": 5,
        "with_gold": 3,
        "recall_at_1": 1 / 3,
        "recall_at_5": 2 / 3,
        "mrr": 0.5,
        "none_rate": 2 / 5,
        "none_precision": 0.5,
        "none_recall": 0.5,
    }
    assert search_metrics([])["mrr"] == 0


def test_rerank_preserves_vector_tail_and_threshold_is_inclusive() -> None:
    case = SearchCase("a", "task", frozenset({"w2"}), ("w1", "w2", "w3"), (0.25, 0.30, 0.31), "w2", "fits")
    assert case.vector(0.25).first_gold_rank() == 2
    assert case.vector(0.20).said_none
    assert case.reranked().ranked == ("w2", "w1", "w3")
    assert worst_errors([case], [case.reranked()]) == []
    assert worst_errors([case], [case.vector(0.25)])[0]["first_gold_rank"] == 2


def test_part_metrics_count_judged_widgets_and_partition_cost() -> None:
    events: list[DecisionEvent] = [
        JudgeEvent(event="judge.verdict", part_id="p1", widget_ref="w1", synthesis_id="s1", attempt=1, accepted=False),
        JudgeEvent(event="judge.verdict", part_id="p1", widget_ref="w1", synthesis_id="s1", attempt=2, accepted=True),
        JudgeEvent(event="judge.verdict", part_id="p2", widget_ref="w1", synthesis_id="s2", attempt=1, accepted=True),
        QuizEvent(
            event="quiz.outcome",
            part_id="p1",
            directive_ref="q1",
            type="single",
            status="dropped",
            drop_reason="verification_failed",
        ),
        QuizEvent(
            event="quiz.outcome",
            part_id="p2",
            directive_ref="q1",
            type="single",
            status="ready",
            drop_reason=None,
        ),
        ResolverEvent(event="resolver.decision", part_id="p1", decision="generated"),
    ]
    stats = decision_metrics(events)
    assert stats["judge"] == {"syntheses_with_verdict": 2, "accepted_first": 0.5, "accepted_by_three": 1.0}
    assert stats["quiz"]["single"] == {
        "directives": 2,
        "dropped": 1,
        "dropped_rate": 0.5,
        "drop_reasons": {"verification_failed": 1},
    }
    assert stats["resolver_share"]["generated"] == 1
    assert distribution(list(range(1, 11))) == {"n": 10, "median": 5.5, "p90": 9}

    part = PartSummaryEvent(
        event="part.summary",
        part_id="p1",
        duration_s=12,
        stage_durations={"resolving": 8},
        usage_by_model={
            "main_pass": {"example": {"input": 1000, "output": 500, "cache_read": 20, "cache_write": 30}},
            "judge": {"example": {"input": 50}},
            "quiz_verify": {"example": {"output": 10}},
            "rerank": {"example": {"input": 10}},
        },
    )
    pending = PendingMetrics(1, 1, 0, 0, 3, {"judge": {"example": {"output": 2}}})
    report = summarize_parts(
        [*events, part],
        {"example": {"input": 3, "output": 15, "cache_read": 0.3, "cache_write": 3.75}},
        {"p1": pending},
    )
    row = report["parts"][0]
    assert row["cost_usd"] == pytest.approx((3000 + 7500 + 6 + 112.5 + 150 + 150 + 30 + 30) / 1_000_000)
    assert row["time_to_publish_s"] == 12
    assert row["duration_s"] == 15
    assert report["pending_widgets"] == {
        "initially_pending": 1,
        "finalized": 1,
        "ready": 1,
        "fallback": 0,
        "remaining": 0,
    }
    assert sum(row["cost_by_stage_usd"].values()) == row["cost_usd"]
    assert sum(report["stage_share_of_total_cost"].values()) == pytest.approx(1)


def test_corpus_split_is_disjoint_balanced_and_reproducible() -> None:
    split = split_chapters(MANIFEST, 42)
    assert split == split_chapters(MANIFEST, 42)
    assert split != split_chapters(MANIFEST, 43)
    train, test = set(split["train"]), set(split["test"])
    assert len(train) == len(test) == 10
    assert train.isdisjoint(test)
    chapters = read_manifest(MANIFEST).chapters
    assert train | test == {row.id for row in chapters}
    for stratum in {(row.discipline, row.lang) for row in chapters}:
        ids = {row.id for row in chapters if (row.discipline, row.lang) == stratum}
        assert abs(len(ids & train) - len(ids & test)) <= 1
