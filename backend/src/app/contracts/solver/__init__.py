"""Immutable contracts of the solver (stories 2.2+)."""

from src.app.contracts.solver.main_pass import (
    DIRECTIVE_KINDS,
    REF_PREFIX,
    DirectiveKind,
    DirectiveSpan,
    MainPassDirective,
    MainPassDraft,
    MainPassInput,
    MainPassResult,
    PartImage,
    ReaderDepth,
    ReaderGoal,
    ReaderLevel,
    ReaderProfile,
)
from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.contracts.solver.widget_candidate import WidgetCandidate, WidgetMatch, WidgetWithDescription

__all__ = [
    "DIRECTIVE_KINDS",
    "REF_PREFIX",
    "DirectiveKind",
    "DirectiveSpan",
    "MainPassDirective",
    "MainPassDraft",
    "MainPassInput",
    "MainPassResult",
    "MergeCandidate",
    "PartImage",
    "ReaderDepth",
    "ReaderGoal",
    "ReaderLevel",
    "ReaderProfile",
    "WidgetCandidate",
    "WidgetMatch",
    "WidgetWithDescription",
]
