from evals.metrics import SearchOutcome, decision_metrics, distribution, search_metrics


def test_search_metrics() -> None:
    scores = search_metrics(
        [
            SearchOutcome(frozenset({"a", "b"}), ("c", "b"), False),
            SearchOutcome(frozenset({"a"}), ("a",), True),
            SearchOutcome(frozenset(), ("c",), True),
            SearchOutcome(frozenset(), ("d",), False),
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
    }


def test_part_metrics_count_attempts_per_part_and_widget() -> None:
    def verdict(part: str, attempt: int, accepted: bool) -> dict[str, object]:
        return {
            "event": "judge.verdict",
            "part_id": part,
            "widget_ref": "widget1",
            "attempt": attempt,
            "accepted": accepted,
        }

    metrics = decision_metrics(
        [
            verdict("a", 1, False),
            verdict("a", 2, True),
            verdict("b", 1, True),
            verdict("c", 1, False),
            verdict("c", 3, False),
            verdict("c", 4, True),
            {"event": "quiz.check", "type": "choice", "outcome": "rewritten"},
            {"event": "quiz.check", "type": "choice", "outcome": "dropped"},
            {"event": "resolver.decision", "decision": "reused"},
        ]
    )
    assert metrics["judge"] == {"syntheses_with_attempts": 3, "accepted_first": 1 / 3, "accepted_within_3": 2 / 3}
    assert metrics["quiz"]["choice"] == {"generated": 2, "dropped": 1, "rate": 0.5}
    assert metrics["resolver"] == {"reused": 1, "configured": 0, "generated": 0, "fallback": 0}
    assert distribution([1.0, 3.0, 2.0, 4.0]) == {"median": 2.5, "p90": 4.0}
    assert distribution([]) == {"median": None, "p90": None}
