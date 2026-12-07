"""Code generation service for ILP 2.5 component synthesis.

This module provides the service layer for generating widgets from design directives,
including schema definitions, prompts, preflight validation, and the Judge.
"""

from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.judge import Judge
from src.app.services.solver.codegen.schemas import (
    DEFAULT_DESIGN_CATALOG_PATH,
    ChecklistRule,
    CodegenResult,
    DesignCatalog,
    GeneratedWidget,
    JudgeIssue,
    JudgeVerdict,
    load_design_catalog,
    validate_against_schema,
)

__all__ = [
    "DEFAULT_DESIGN_CATALOG_PATH",
    "ChecklistRule",
    "CodeGenerator",
    "CodegenResult",
    "DesignCatalog",
    "GeneratedWidget",
    "Judge",
    "JudgeIssue",
    "JudgeVerdict",
    "load_design_catalog",
    "validate_against_schema",
]
