"""Preflight validation for generated TSX code.

Detects obvious issues before running the sandbox:
- Disallowed imports
- Forbidden tokens (fetch, eval, etc.)
- Size limits

This provides fast rejection of obviously problematic code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

# Allowed widget imports from requirements
ALLOWED_IMPORTS: list[str] = [
    "react",
    "react/jsx-runtime",
    "d3",
    "@grasp/primitives/ui",
]

# Forbidden patterns in generated code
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


@dataclass(frozen=True)
class PreflightIssue:
    """Issue detected during preflight validation.

    Attributes:
        check_id: Identifier for the check (e.g., IMPORTS, SIZE).
        severity: Always "blocker" for preflight issues.
        message: Description of the issue.
        fix_hint: Suggested fix.
    """

    check_id: str
    severity: Literal["blocker"]
    message: str
    fix_hint: str


def preflight(source_tsx: str, max_bytes: int = 20 * 1024) -> tuple[PreflightIssue, ...]:
    """Validate generated TSX code before running in sandbox.

    Detects disallowed imports and forbidden tokens, checks size limits.

    Args:
        source_tsx: The generated TypeScript TSX code.
        max_bytes: Maximum allowed UTF-8 size in bytes (default 20KB).

    Returns:
        Tuple of PreflightIssue found (empty tuple if valid).
    """
    issues: list[PreflightIssue] = []

    # Check UTF-8 size
    utf8_size = len(source_tsx.encode("utf-8"))
    if utf8_size > max_bytes:
        issues.append(
            PreflightIssue(
                check_id="SIZE",
                severity="blocker",
                message=f"Source size {utf8_size} bytes exceeds maximum {max_bytes} bytes",
                fix_hint="Remove unnecessary code or reduce widget complexity",
            )
        )

    # Check for disallowed imports
    # Find all import statements and extract module paths
    # Handle: import X from "Y", import "Y", import {X} from "Y"
    # Pattern: after 'import' keyword, find quoted string that's the module path

    # Match: from "..." at end of line
    from_matcher = re.compile(r'\bfrom\b\s+"([^"]+)"', re.IGNORECASE)
    from_single_matcher = re.compile(r"\bfrom\b\s+'([^']+)'", re.IGNORECASE)

    # Match: import "..." at start (side-effect import)
    import_matcher = re.compile(r'\bimport\b\s+"([^"]+)"', re.IGNORECASE)
    import_single_matcher = re.compile(r"\bimport\b\s+'([^']+)'", re.IGNORECASE)

    # Process all matches
    all_matches = []
    for match in from_matcher.finditer(source_tsx):
        all_matches.append(match)
    for match in from_single_matcher.finditer(source_tsx):
        all_matches.append(match)
    for match in import_matcher.finditer(source_tsx):
        all_matches.append(match)
    for match in import_single_matcher.finditer(source_tsx):
        all_matches.append(match)

    # Deduplicate by position and check each import
    seen_positions = set()
    for match in all_matches:
        if match.start() in seen_positions:
            continue
        seen_positions.add(match.start())

        import_path = match.group(1).split("?")[0].split("#")[0]  # Strip query/hash

        # Check if import starts with any allowed prefix
        is_allowed = any(import_path == allowed or import_path.startswith(f"{allowed}/") for allowed in ALLOWED_IMPORTS)

        if not is_allowed:
            issues.append(
                PreflightIssue(
                    check_id="IMPORTS",
                    severity="blocker",
                    message=f"Disallowed import: '{import_path}'",
                    fix_hint=f"Use only these imports: {', '.join(ALLOWED_IMPORTS)}",
                )
            )

    # Check for forbidden tokens
    for token in FORBIDDEN_TOKENS:
        # Use word boundary for most tokens
        if token in ("import(", "eval(", "new Function"):
            pattern = re.compile(re.escape(token))
        else:
            # For some tokens, use word boundary to avoid false positives
            pattern = re.compile(r"\b" + re.escape(token) + r"\b")

        if pattern.search(source_tsx):
            issues.append(
                PreflightIssue(
                    check_id="TOKEN",
                    severity="blocker",
                    message=f"Forbidden token used: '{token}'",
                    fix_hint=f"Remove usage of '{token}' from the generated code",
                )
            )

    return tuple(issues)
