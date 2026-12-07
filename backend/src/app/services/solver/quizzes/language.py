"""Detect clear language switches in learner-facing quiz text."""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from typing import Literal

from langdetect import PROFILES_DIRECTORY, DetectorFactory, LangDetectException  # type: ignore[import-untyped]
from markdown_it import MarkdownIt

from src.app.services.solver.quizzes.schemas import (
    MultipleChoiceQuiz,
    NumericQuiz,
    OrderingQuiz,
    Quiz,
    SingleChoiceQuiz,
)

type _Script = Literal["LATIN", "CYRILLIC"]

_MARKDOWN = MarkdownIt("commonmark")
_RST_CODE = re.compile(
    r"(?m)^(?P<indent>[ \t]*)\.\. (?:code(?:-block)?|sourcecode|doctest|testcode|testoutput|literalinclude)"
    r"::[^\n]*(?:\n|$)(?:[ \t]*\n|(?P=indent)[ \t]+\S[^\n]*(?:\n|$))*"
)
_RST_LITERAL = re.compile(
    r"(?m)^(?P<indent>[ \t]*)(?P<intro>.*?)::[ \t]*\n[ \t]*\n"
    r"(?:(?P=indent)[ \t]+\S[^\n]*(?:\n|$)|[ \t]*\n)+"
)
_RST_ROLE = re.compile(r"(?::[a-z][\w-]*)+:(?=`)")
_WORDS = re.compile(r"[^\W\d_]+")
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n")


@dataclass(frozen=True, slots=True)
class SourceLanguage:
    script: _Script
    language: str | None


def source_language(fragment: str) -> SourceLanguage | None:
    """Identify the source language only when there is enough instructional prose."""
    prose = _prose(fragment)
    script = _dominant_script(prose, minimum_letters=32)
    if script is None:
        return None
    return SourceLanguage(script, _confident_language(prose))


def mismatched_language_fields(quiz: Quiz, source: SourceLanguage) -> list[str]:
    """Return field names for a clear script switch or corroborated language switch."""
    mismatched: set[str] = set()
    foreign: dict[str, list[tuple[str, str]]] = {}
    names: list[str] = []
    for name, text in _learner_text(quiz):
        names.append(name)
        prose = _prose(text)
        script = _dominant_script(prose, minimum_letters=14)
        if script is None:
            continue
        if script != source.script:
            mismatched.add(name)
        elif source.language is not None and (language := _confident_language(prose)) not in (None, source.language):
            assert language is not None
            foreign.setdefault(language, []).append((name, prose))
    for fields in foreign.values():
        # Short prose can resemble another language. Demand corroboration
        # across fields or across sentences within a single field.
        if len(fields) > 1:
            mismatched.update(name for name, _ in fields)
        else:
            ((name, prose),) = fields
            if len([sample for sample in _SENTENCES.split(prose) if _predict_language(sample) is not None]) > 1:
                mismatched.add(name)
    return [name for name in names if name in mismatched]


def _learner_text(quiz: Quiz) -> Iterator[tuple[str, str]]:
    yield "prompt", quiz.prompt
    yield "explanation", quiz.explanation
    if isinstance(quiz, (SingleChoiceQuiz, MultipleChoiceQuiz)):
        for index, option in enumerate(quiz.options):
            yield f"options[{index}].text", option.text
            if option.why_wrong:
                yield f"options[{index}].why_wrong", option.why_wrong
    if isinstance(quiz, OrderingQuiz):
        for index, item in enumerate(quiz.items):
            yield f"items[{index}].text", item.text
    if isinstance(quiz, (OrderingQuiz, NumericQuiz)):
        for index, mistake in enumerate(quiz.common_mistakes):
            yield f"common_mistakes[{index}]", mistake
    if isinstance(quiz, NumericQuiz):
        yield "unit", quiz.unit
        for index, step in enumerate(quiz.steps):
            yield f"steps[{index}].comment", step.comment


def _prose(text: str) -> str:
    text = _RST_CODE.sub("\n", text.expandtabs(8))
    text = _RST_LITERAL.sub(r"\g<indent>\g<intro>\n\n", text)
    text = _RST_ROLE.sub("", text)
    return "\n".join(
        " ".join(child.content for child in token.children or () if child.type == "text")
        for token in _MARKDOWN.parse(text)
        if token.type == "inline"
    )


def _dominant_script(text: str, *, minimum_letters: int) -> _Script | None:
    words = _WORDS.findall(text)
    if len(words) < 2:
        return None
    counts = Counter(
        unicodedata.name(letter, "").partition(" ")[0] for word in words for letter in word if letter.isalpha()
    )
    total = counts.total()
    for script in ("LATIN", "CYRILLIC"):
        if counts[script] >= minimum_letters and counts[script] >= total * 0.92:
            return script
    return None


@cache
def _detector_factory() -> DetectorFactory:
    factory = DetectorFactory()
    factory.load_profile(PROFILES_DIRECTORY)
    factory.seed = 0
    return factory


def _predict_language(text: str) -> str | None:
    words = _WORDS.findall(text)
    if len(words) < 8 or sum(len(word) for word in words) < 45:
        return None
    try:
        detector = _detector_factory().create()
        detector.append(" ".join(words))
        predictions = detector.get_probabilities()
    except LangDetectException:
        return None
    if predictions and predictions[0].prob >= 0.995:
        language: str = predictions[0].lang
        return language
    return None


def _confident_language(text: str) -> str | None:
    language = _predict_language(text)
    if language is not None and all(_predict_language(sample) in (None, language) for sample in _SENTENCES.split(text)):
        return language
    return None
