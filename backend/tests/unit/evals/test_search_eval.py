import pytest

from evals.search_eval import SearchCase, sweep_thresholds

pytestmark = pytest.mark.unit


def test_sweep_uses_only_points_within_production_cutoff() -> None:
    assert sweep_thresholds(0.4449) == (0.20, 0.25, 0.30, 0.35, 0.40)
    assert sweep_thresholds(0.45)[-1] == 0.45
    assert sweep_thresholds(0.19) == ()


def test_vector_threshold_keeps_production_priority_among_eligible_candidates() -> None:
    case = SearchCase(
        "intent",
        "question",
        frozenset({"tail"}),
        ("hinted", "tail", "other"),
        (0.41, 0.23, 0.22),
        None,
        "",
    )
    assert case.vector(0.42).ranked == ("hinted", "tail", "other")
    assert case.vector(0.30).ranked == ("tail", "other")
    assert case.vector(0.30).first_gold_rank() == 1
    assert case.vector(0.20).said_none
