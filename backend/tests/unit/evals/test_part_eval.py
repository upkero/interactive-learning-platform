from dataclasses import replace

import pytest

from evals.datasets_io import MANIFEST, MIN_GOLD_INTENTS
from evals.part_eval import plan_parts, stable_part_id
from src.app.contracts.documents.part_plan import PartPlan
from src.app.core.settings.solver import SolverSettings

pytestmark = pytest.mark.unit


def test_eval_plan_has_enough_widget_slots_and_keeps_chapters_disjoint() -> None:
    train = plan_parts(MANIFEST, "train", 42, None)
    held_out = plan_parts(MANIFEST, "test", 42, None)
    assert {row.chapter.id for row in train}.isdisjoint(row.chapter.id for row in held_out)
    assert sum(len(row.plans) for row in held_out) * SolverSettings().max_widgets_per_part >= MIN_GOLD_INTENTS


def test_part_id_is_stable_and_tracks_the_dataset_and_part_input() -> None:
    part = PartPlan(0, "title", ("topic",), ((0, 4),), 1, "text")
    original = stable_part_id("manifest", 42, "chapter", part)
    assert original == stable_part_id("manifest", 42, "chapter", replace(part))
    assert original != stable_part_id("manifest", 42, "chapter", replace(part, index=1))
    assert original != stable_part_id("manifest", 42, "chapter", replace(part, markdown="other"))
    assert original != stable_part_id("another", 42, "chapter", part)
    assert original != stable_part_id("manifest", 43, "chapter", part)
