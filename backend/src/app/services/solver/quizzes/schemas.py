"""Pydantic models for quiz types: single_choice, multiple_choice, ordering, numeric."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(description="Exercise text, Markdown")
    explanation: str = Field(description="Walkthrough of the correct answer with a reference to the material")


class Option(BaseModel):
    id: str = Field(pattern=r"^[a-g]$")
    text: str
    why_wrong: str | None = Field(default=None, description="For a wrong option: the misconception behind it")


class SingleChoiceQuiz(_Base):
    type: Literal["single_choice"] = "single_choice"
    options: list[Option] = Field(min_length=3, max_length=6)
    correct_id: str

    @model_validator(mode="after")
    def _check(self) -> "SingleChoiceQuiz":
        check_options(self.options, {self.correct_id})
        return self


class MultipleChoiceQuiz(_Base):
    type: Literal["multiple_choice"] = "multiple_choice"
    options: list[Option] = Field(min_length=4, max_length=6)
    correct_ids: list[str] = Field(min_length=2)

    @model_validator(mode="after")
    def _check(self) -> "MultipleChoiceQuiz":
        check_options(self.options, set(self.correct_ids))
        if set(o.id for o in self.options) == set(self.correct_ids):
            raise ValueError("Cannot have all options correct in multiple choice")
        return self


class OrderingQuiz(_Base):
    type: Literal["ordering"] = "ordering"
    items: list[Option] = Field(min_length=3, max_length=7)
    correct_order: list[str]
    common_mistakes: list[str] = Field(min_length=1, description="Typical wrong orders and why")

    @model_validator(mode="after")
    def _check(self) -> "OrderingQuiz":
        item_ids = [o.id for o in self.items]
        if set(self.correct_order) != set(item_ids) or len(self.correct_order) != len(item_ids):
            raise ValueError("correct_order must be a permutation of item ids")
        for item in self.items:
            if item.why_wrong is not None and len(item.why_wrong) < 20:
                raise ValueError(f"why_wrong must be at least 20 characters for id '{item.id}'")
        return self


class Given(BaseModel):
    name: Annotated[str, Field(pattern=r"^[a-z_][a-z0-9_]*$")]
    value: float

    def __hash__(self) -> int:
        return hash((self.name, self.value))


class Step(BaseModel):
    name: Annotated[str, Field(pattern=r"^[a-z_][a-z0-9_]*$")]
    expr: str = Field(max_length=200, description="Expression over given and previous steps, Python syntax")
    comment: str


class NumericQuiz(_Base):
    type: Literal["numeric"] = "numeric"
    given: list[Given]
    steps: list[Step] = Field(min_length=1)
    answer: float
    unit: str = ""
    tolerance: float = Field(default=0.01, gt=0, le=0.1)
    common_mistakes: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> "NumericQuiz":
        given_names = {g.name for g in self.given}
        for step in self.steps:
            if step.name in given_names:
                raise ValueError(f"Step '{step.name}' must not shadow given name")
        for item in self.steps:
            if len(item.expr) > 200:
                raise ValueError("Expression must not exceed 200 characters")
        return self


Quiz = Annotated[
    SingleChoiceQuiz | MultipleChoiceQuiz | OrderingQuiz | NumericQuiz,
    Field(discriminator="type"),
]

QuizAdapter: TypeAdapter[Quiz] = TypeAdapter(Quiz)

QUIZ_SCHEMAS: dict[str, type[_Base]] = {
    q.model_fields["type"].default: q for q in (SingleChoiceQuiz, MultipleChoiceQuiz, OrderingQuiz, NumericQuiz)
}


def check_options(options: list[Option], correct_ids: set[str], is_single: bool = True) -> None:
    """Validate options: unique ids, correct_ids among them, why_wrong >= 20 for wrong options.

    For single_choice: exactly one correct_id, all wrong options must have why_wrong >= 20.
    For multiple_choice: 2+ correct_ids, all wrong options must have why_wrong >= 20.
    Correct options may have why_wrong=None (typically None).
    """
    ids = [o.id for o in options]
    if len(ids) != len(set(ids)):
        raise ValueError("Option ids must be unique")

    for correct_id in correct_ids:
        if correct_id not in ids:
            raise ValueError(f"correct_id '{correct_id}' not found in options")

    for option in options:
        if option.id not in correct_ids:
            # This is a wrong option - must have why_wrong >= 20
            if option.why_wrong is None:
                raise ValueError(f"wrong option id '{option.id}' must have why_wrong")
            if len(option.why_wrong) < 20:
                raise ValueError(f"why_wrong must be at least 20 characters for wrong option id '{option.id}'")
