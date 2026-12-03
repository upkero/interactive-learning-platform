"""CodegenIssue and CodegenFeedback contracts.

Defines issue structure for reporting problems and feedback for retries.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class CodegenIssue:
    """Issue detected during code generation or preflight validation.

    Attributes:
        check_id: Identifier for the check (e.g., DS-01, SEM-01, RUNTIME).
        severity: Level of severity - blocker (must fix), major (should fix), minor (optional).
        message: Human-readable description of the issue.
        fix_hint: Suggested fix for the issue.
    """

    check_id: str
    severity: Literal["blocker", "major", "minor"]
    message: str
    fix_hint: str


@dataclass(frozen=True)
class CodegenFeedback:
    """Feedback from rejected generation attempt.

    Attributes:
        attempt: Attempt number (1-indexed).
        previous_source: The TSX source from the rejected attempt.
        issues: List of issues found in the previous attempt.
    """

    attempt: int
    previous_source: str
    issues: tuple[CodegenIssue, ...]
