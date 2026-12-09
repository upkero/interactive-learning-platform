import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Never

import pytest
from pydantic import BaseModel

from evals.datasets_io import MANIFEST, MIN_GOLD_INTENTS
from evals.part_eval import plan_parts, stable_part_id
from evals.usage_recording import UsageRecordingLLMClient
from src.app.contracts.documents.part_plan import PartPlan
from src.app.contracts.llm.llm_message import LLMMessage
from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.token_usage import TokenUsage
from src.app.contracts.pipeline import quiz_key
from src.app.core.settings.solver import SolverSettings
from src.app.services.solver.quizzes.prompts import build_verifier_request
from src.app.services.solver.quizzes.schemas import Option, SingleChoiceQuiz
from tests.support.fakes.llm.llm_client import FakeLLMClient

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


class VerifierAnswer(BaseModel):
    choice: str


async def test_quiz_verify_reuses_the_cache_after_reprovisioning(tmp_path: Path) -> None:
    plan = PartPlan(0, "title", ("topic",), ((0, 4),), 1, "text")
    quiz = SingleChoiceQuiz(
        prompt="Which option is correct?",
        explanation="A follows from the material.",
        options=[
            Option(id="a", text="A"),
            Option(id="b", text="B", why_wrong="The source does not support this inference."),
            Option(id="c", text="C", why_wrong="This premise contradicts the source."),
        ],
        correct_id="a",
    )
    usage = TokenUsage(13, 7, 0, 0)
    first_client = FakeLLMClient(structured=[VerifierAnswer(choice="a")], usage=usage)
    repeat_client = FakeLLMClient()
    first = UsageRecordingLLMClient(first_client, tmp_path, enabled=True, namespace="test")
    repeat = UsageRecordingLLMClient(repeat_client, tmp_path, enabled=True, namespace="test")
    first_id = stable_part_id("manifest", 42, "chapter", plan)
    repeat_id = stable_part_id("manifest", 42, "chapter", replace(plan))

    original = await first.complete_structured(
        build_verifier_request(quiz, "text", quiz_key(first_id, 0)), VerifierAnswer
    )
    replayed = await repeat.complete_structured(
        build_verifier_request(quiz, "text", quiz_key(repeat_id, 0)), VerifierAnswer
    )

    assert repeat_client.requests == []
    assert repeat.hits_by_purpose == {"quiz_verify": 1}
    assert replayed.value == original.value
    assert replayed.usage == original.usage == usage


@pytest.mark.parametrize("enabled", [False, True])
async def test_started_llm_call_cancelled_with_unknown_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def wait_for_response(request: LLMRequest, schema: type[VerifierAnswer]) -> Never:
        started.set()
        await release.wait()
        raise AssertionError("The provider call should have been cancelled.")

    inner = FakeLLMClient()
    monkeypatch.setattr(inner, "complete_structured", wait_for_response)
    client = UsageRecordingLLMClient(inner, tmp_path, enabled=enabled, namespace="test")
    request = LLMRequest(purpose="quiz_verify", messages=(LLMMessage(role="user", content="test"),), max_tokens=50)
    task = asyncio.create_task(client.complete_structured(request, VerifierAnswer))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert client.cancelled_llm_calls == 1
    assert client.failed_calls_without_usage == 1
    assert client.calls_without_usage == 0
