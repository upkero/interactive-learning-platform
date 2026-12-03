"""Code generation contracts for ILP 2.5 component synthesis.

This module defines data contracts exchanged between components:
- CodegenRequest: Input to the generator (intent, source fragment, mode)
- CodegenIssue: Single issue detected during code generation
- CodegenFeedback: Feedback with issues for retry
"""

from src.app.contracts.codegen.issue import CodegenFeedback, CodegenIssue
from src.app.contracts.codegen.request import CodegenRequest

__all__ = ["CodegenFeedback", "CodegenIssue", "CodegenRequest"]
