from logging import getLogger

import pytest

from evals.decision_events import DECISION_EVENT_ADAPTER, JudgeEvent, QuizEvent, ResolverEvent
from evals.metrics import SearchOutcome, decision_metrics, distribution, search_metrics
from src.app.observability.decision_log import DecisionLog
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector

pytestmark = pytest.mark.unit


def test_search_metrics() -> None:
    scores = search_metrics(
        [
            SearchOutcome("0", frozenset({"a", "b"}), ("c", "b"), False),
            SearchOutcome("1", frozenset({"a"}), ("a",), True),
            SearchOutcome("2", frozenset(), ("c",), True),
            SearchOutcome("3", frozenset(), ("d",), False),
        ]
    )
    assert scores == {
        "recall_at_1": 0.0,
        "recall_at_5": 0.5,
        "mrr": 0.25,
        "none_rate": 0.5,
        "none_precision": 0.5,
        "none_recall": 0.5,
        "n": 4,
        "with_gold": 2,
    }


def test_part_metrics_count_attempts_per_synthesis() -> None:
    def verdict(part: str, attempt: int, accepted: bool) -> JudgeEvent:
        return JudgeEvent(
            event="judge.verdict",
            part_id=part,
            widget_ref="widget1",
            synthesis_id=part,
            attempt=attempt,
            accepted=accepted,
        )

    metrics = decision_metrics(
        [
            verdict("a", 1, False),
            verdict("a", 2, True),
            verdict("b", 1, True),
            verdict("c", 1, False),
            verdict("c", 3, False),
            verdict("c", 4, True),
            QuizEvent(
                event="quiz.outcome",
                part_id="a",
                directive_ref="q1",
                type="choice",
                status="ready",
                drop_reason=None,
            ),
            QuizEvent(
                event="quiz.outcome",
                part_id="a",
                directive_ref="q2",
                type="choice",
                status="dropped",
                drop_reason="verification_failed",
            ),
            ResolverEvent(event="resolver.decision", part_id="a", decision="reused"),
        ]
    )
    assert metrics["judge"] == {"syntheses_with_verdict": 3, "accepted_first": 1 / 3, "accepted_by_three": 2 / 3}
    assert metrics["quiz"]["choice"] == {
        "directives": 2,
        "dropped": 1,
        "dropped_rate": 0.5,
        "drop_reasons": {"verification_failed": 1},
    }
    assert metrics["resolver"] == {"reused": 1, "configured": 0, "generated": 0, "fallback": 0}
    assert distribution([1.0, 3.0, 2.0, 4.0]) == {"n": 4, "median": 2.5, "p90": 4.0}
    assert distribution([]) == {"n": 0, "median": None, "p90": None}


def test_judge_rates_without_verdicts_are_unmeasured() -> None:
    assert decision_metrics([])["judge"] == {
        "syntheses_with_verdict": 0,
        "accepted_first": None,
        "accepted_by_three": None,
    }


def test_pending_retry_has_its_own_synthesis_for_the_same_slot() -> None:
    initial = JudgeEvent(
        event="judge.verdict", part_id="part", widget_ref="w1", synthesis_id="initial", attempt=1, accepted=False
    )
    retry = JudgeEvent(
        event="judge.verdict", part_id="part", widget_ref="w1", synthesis_id="retry", attempt=1, accepted=True
    )

    assert decision_metrics([initial, retry])["judge"] == {
        "syntheses_with_verdict": 2,
        "accepted_first": 0.5,
        "accepted_by_three": 0.5,
    }


def test_quiz_drop_reason_groups_numeric_mismatches_and_keeps_details(caplog: pytest.LogCaptureFixture) -> None:
    logger = getLogger("test.grasp.decisions")
    decisions = DecisionLog(metrics=RecordingMetricsCollector(), logger=logger)
    details = ["steps give 4, answer 5", "steps give 3, answer 6"]

    with caplog.at_level("INFO", logger=logger.name):
        for index, detail in enumerate(details):
            decisions.quiz_outcome(
                directive_ref=f"q{index}",
                quiz_type="numeric",
                status="dropped",
                drop_reason=f"recompute_mismatch: {detail}",
            )

    events = [DECISION_EVENT_ADAPTER.validate_python({**vars(record), "part_id": "p1"}) for record in caplog.records]
    assert [event.drop_detail for event in events if isinstance(event, QuizEvent)] == details
    assert decision_metrics(events)["quiz"]["numeric"] == {
        "directives": 2,
        "dropped": 2,
        "dropped_rate": 1.0,
        "drop_reasons": {"recompute_mismatch": 2},
    }
