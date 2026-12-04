"""Preflight validation for generated TSX code.

Detects obvious issues before running the sandbox:
- empty source
- disallowed imports
- forbidden tokens (fetch, eval, etc.)
- size limits

This is a fast filter, not a security boundary: the sandbox, CSP and iframe of story
3.5 are the real protection.
"""

from __future__ import annotations

import re

from src.app.contracts.codegen.issue import CodegenIssue

# Matches ALLOWED_WIDGET_IMPORTS in the story 1.11 widget protocol.
ALLOWED_IMPORTS: list[str] = [
    "react",
    "react/jsx-runtime",
    "d3",
    "@grasp/primitives/ui",
]

# Forbidden patterns in generated code.
FORBIDDEN_TOKENS: list[str] = [
    "fetch",
    "XMLHttpRequest",
    "WebSocket",
    "import(",
    "eval(",
    "new Function",
    "localStorage",
    "document.cookie",
    "window.parent",
    "window.top",
    "postMessage",
]

_IMPORT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bfrom\s+[\"']([^\"']+)[\"']"),
    re.compile(r"\bimport\s+[\"']([^\"']+)[\"']"),
)


def preflight(source_tsx: str, max_bytes: int = 20 * 1024) -> tuple[CodegenIssue, ...]:
    """Validate generated TSX code before running it in the sandbox.

    Args:
        source_tsx: The generated TypeScript TSX code.
        max_bytes: Maximum allowed UTF-8 size in bytes (default 20 KiB).

    Returns:
        Issues found; an empty tuple means the code passed the preflight.
    """
    if not source_tsx.strip():
        return (
            CodegenIssue(
                check_id="EMPTY_SOURCE",
                severity="blocker",
                message="The generated widget source is empty.",
                fix_hint="Return the complete TSX component with a default export.",
            ),
        )

    issues: list[CodegenIssue] = []

    utf8_size = len(source_tsx.encode("utf-8"))
    if utf8_size > max_bytes:
        issues.append(
            CodegenIssue(
                check_id="SIZE",
                severity="blocker",
                message=f"Source size {utf8_size} bytes exceeds the maximum of {max_bytes} bytes",
                fix_hint="Remove unnecessary code or reduce the widget complexity",
            )
        )

    for import_path in _extract_imports(source_tsx):
        if import_path not in ALLOWED_IMPORTS:
            issues.append(
                CodegenIssue(
                    check_id="IMPORTS",
                    severity="blocker",
                    message=f"Disallowed import: '{import_path}'",
                    fix_hint=f"Use only these imports: {', '.join(ALLOWED_IMPORTS)}",
                )
            )

    for token in FORBIDDEN_TOKENS:
        if _contains_token(source_tsx, token):
            issues.append(
                CodegenIssue(
                    check_id="TOKEN",
                    severity="blocker",
                    message=f"Forbidden token used: '{token}'",
                    fix_hint=f"Remove the usage of '{token}' from the generated code",
                )
            )

    return tuple(issues)


def _extract_imports(source_tsx: str) -> list[str]:
    """Return module paths imported by the source, in order of appearance."""
    matches: list[tuple[int, str]] = []
    for pattern in _IMPORT_PATTERNS:
        for match in pattern.finditer(source_tsx):
            matches.append((match.start(), match.group(1)))
    return [path for _, path in sorted(matches)]


def _contains_token(source_tsx: str, token: str) -> bool:
    """Check for a forbidden token, ignoring word boundaries where they do not apply."""
    if token in ("import(", "eval(", "new Function"):
        return token in source_tsx
    return re.search(rf"\b{re.escape(token)}\b", source_tsx) is not None
