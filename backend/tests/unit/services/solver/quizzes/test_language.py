"""Language checks ignore code and require enough evidence to flag a switch."""

import pytest

from src.app.services.solver.quizzes.language import mismatched_language_fields, source_language
from src.app.services.solver.quizzes.schemas import Given, NumericQuiz, Step

pytestmark = pytest.mark.unit

_ENGLISH = (
    "A neuron takes several inputs and computes a weighted sum. "
    "The activation function processes this sum and determines the output of the neuron."
)
_GERMAN = (
    "Wie verändert sich die Ausgabe des Neurons, wenn das Gewicht eines Eingabewerts deutlich erhöht wird?",
    "Das Gewicht bestimmt, wie stark ein Eingabewert zur gewichteten Summe des Neurons beiträgt.",
)
_SLOVENIAN = (
    "Kako se spremeni izhod nevrona, če se utež ene vhodne vrednosti poveča?",
    "Utež določa, koliko posamezna vhodna vrednost prispeva k uteženi vsoti v nevronu.",
)
_RUSSIAN = (
    "Как изменится выход нейрона, если увеличить вес одного входного значения?",
    "Вес определяет вклад входного значения в общую сумму, которую вычисляет нейрон.",  # noqa: RUF001
)


def _quiz(prompt: str, explanation: str) -> NumericQuiz:
    return NumericQuiz(
        prompt=prompt,
        explanation=explanation,
        given=[Given(name="weight", value=1)],
        steps=[Step(name="result", expr="weight * 2", comment="Multiply by two.")],
        answer=2,
        common_mistakes=["The weight is not the answer."],
    )


@pytest.mark.parametrize(("prompt", "explanation"), [_GERMAN, _SLOVENIAN, _RUSSIAN], ids=["de", "sl", "ru"])
def test_flag_an_english_source_becoming_a_different_language(prompt: str, explanation: str) -> None:
    source = source_language(_ENGLISH)
    assert source is not None and source.language == "en"
    assert mismatched_language_fields(_quiz(prompt, explanation), source) == ["prompt", "explanation"]


def test_ignore_markdown_and_rst_code_in_source_and_quiz() -> None:
    cyrillic_code = "print('Длинный пример кириллического текста, который находится внутри программы')"
    source = source_language(
        f"{_ENGLISH}\n\nExample::\n\n   {cyrillic_code}\n\n"
        f".. code-block:: python\n\n   {cyrillic_code}\n\n"
        f"```python\n{cyrillic_code}\n```\n\n:func:`{cyrillic_code}`"
    )
    assert source is not None and source.script == "LATIN" and source.language == "en"
    assert (
        mismatched_language_fields(_quiz(f"What changes?\n\n```python\n{cyrillic_code}\n```", _ENGLISH), source) == []
    )


@pytest.mark.parametrize(
    "text",
    [
        "Calculate twice.",
        "```python\nprint('A long program string without prose in the exercise')\n```",
        _ENGLISH + " " + " ".join(_RUSSIAN),
    ],
)
def test_no_language_requirement_for_short_code_or_mixed_source(text: str) -> None:
    assert source_language(text) is None


def test_same_script_bilingual_source_keeps_only_script_hint() -> None:
    source = source_language(_ENGLISH + "\n\n" + " ".join(_GERMAN))
    assert source is not None and source.script == "LATIN"
    assert source.language is None
    assert mismatched_language_fields(_quiz(*_GERMAN), source) == []


def test_short_terms_in_another_script_do_not_trigger_repair() -> None:
    source = source_language(_ENGLISH)
    assert source is not None
    assert mismatched_language_fields(_quiz("Москва", "Use the weighted sum."), source) == []
