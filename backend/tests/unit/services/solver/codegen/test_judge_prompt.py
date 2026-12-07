"""Tests for the judge system prompt content."""

from __future__ import annotations

import pytest

from src.app.services.solver.codegen.prompts import build_judge_system
from src.app.services.solver.codegen.schemas import (
    DEFAULT_DESIGN_CATALOG_PATH,
    load_design_catalog,
)

pytestmark = pytest.mark.unit


class TestJudgeSystemPrompt:
    """Tests for the judge system prompt content."""

    def test_system_prompt_contains_all_ds_rules(self) -> None:
        """Test that the system prompt contains all DS-01 through DS-10 rules."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        # Check all 10 DS rules are present
        for i in range(1, 11):
            rule_id = f"DS-{i:02d}"
            assert rule_id in system_prompt, f"Missing {rule_id} in system prompt"

    def test_system_prompt_contains_sem_rules(self) -> None:
        """Test that the system prompt contains SEM-01, SEM-02, SEM-03."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        assert "SEM-01" in system_prompt
        assert "SEM-02" in system_prompt
        assert "SEM-03" in system_prompt

    def test_system_prompt_contains_acceptance_criterion(self) -> None:
        """Test that the system prompt defines the acceptance criterion."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        assert "acceptance" in system_prompt.lower()
        assert "blocker" in system_prompt.lower()
        assert "major" in system_prompt.lower()
        assert "Omit rules that pass or do not apply" in system_prompt

    def test_system_prompt_contains_screenshot_instructions(self) -> None:
        """Test that the system prompt has screenshot referencing instructions."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        assert "screenshot" in system_prompt.lower()
        assert "#1" in system_prompt or "number" in system_prompt.lower()

    def test_system_prompt_lists_rules_verbatim(self) -> None:
        """Test that checklist rules appear verbatim in the judge prompt."""
        catalog = load_design_catalog(DEFAULT_DESIGN_CATALOG_PATH)
        system_prompt = build_judge_system(catalog)

        for rule in catalog.checklist:
            # The rule text should appear in the prompt
            assert rule.rule in system_prompt, f"Rule {rule.id} text not found verbatim"
            assert f"- {rule.id} [{rule.severity}]:" in system_prompt
