"""Typed subset of decision logs consumed by the evaluation."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter


class JudgeEvent(BaseModel):
    event: Literal["judge.verdict"]
    part_id: str
    widget_ref: str
    synthesis_id: str
    attempt: int
    accepted: bool


class QuizEvent(BaseModel):
    event: Literal["quiz.outcome"]
    part_id: str
    directive_ref: str
    type: str
    status: Literal["ready", "dropped"]
    drop_reason: str | None
    drop_detail: str | None = None


class ResolverEvent(BaseModel):
    event: Literal["resolver.decision"]
    part_id: str
    decision: Literal["reused", "configured", "generated", "fallback"]


type UsageByModel = dict[str, dict[str, dict[str, int]]]


class PartSummaryEvent(BaseModel):
    event: Literal["part.summary"]
    part_id: str
    duration_s: float
    stage_durations: dict[str, float]
    usage_by_model: UsageByModel


type DecisionEvent = JudgeEvent | QuizEvent | ResolverEvent | PartSummaryEvent
DECISION_EVENTS = frozenset({"judge.verdict", "quiz.outcome", "resolver.decision", "part.summary"})
DECISION_EVENT_ADAPTER: TypeAdapter[DecisionEvent] = TypeAdapter(Annotated[DecisionEvent, Field(discriminator="event")])
