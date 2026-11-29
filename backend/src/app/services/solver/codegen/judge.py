"""Judge for generated widgets.

Evaluates a generated widget against design-system rules and semantic checks
using the LLM as a strict reviewer. Returns a structured verdict with
accept/reject decision and detailed issues.
"""

from __future__ import annotations

import json

from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.llm.image_part import ImagePart
from src.app.contracts.llm.llm_message import LLMMessage
from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.system_block import SystemBlock
from src.app.contracts.llm.text_part import TextPart
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.llm.structured import call_structured
from src.app.services.solver.codegen.prompts import SEMANTIC_CHECKS, build_judge_system
from src.app.services.solver.codegen.schemas import DesignCatalog, GeneratedWidget, JudgeIssue, JudgeVerdict

_SEVERITY_RANK = {"minor": 0, "major": 1, "blocker": 2}


class Judge:
    """Strict reviewer for generated interactive study widgets.

    The judge evaluates a widget against the design-system checklist (DS-01..DS-10)
    and semantic checks (SEM-01..SEM-03) using screenshots and the generated code.
    """

    def __init__(self, *, llm: LLMClient, catalog: DesignCatalog) -> None:
        """Initialize the judge with an LLM client and the shared design catalog.

        Args:
            llm: LLM client implementing the LLMClient interface.
            catalog: Design system checklist shared with the generator.
        """
        self._llm = llm
        self._system_prompt = build_judge_system(catalog)
        self._severity_by_rule = {rule.id: rule.severity for rule in (*catalog.checklist, *SEMANTIC_CHECKS)}

    async def evaluate(
        self,
        request: CodegenRequest,
        draft: GeneratedWidget,
        run: SandboxRunResult,
    ) -> JudgeVerdict:
        """Evaluate a generated widget and return a verdict.

        Args:
            request: The original codegen request with intent, source, mode, locale.
            draft: The generated widget with TSX source and parameter sets.
            run: Sandbox execution result with screenshots and console errors.

        Returns:
            JudgeVerdict with accept flag and list of issues.
        """
        # Build the user message with all context and screenshots
        user_content = self._build_user_content(request, draft, run)

        # Build the LLM request
        llm_request = LLMRequest(
            purpose="judge",
            system=(SystemBlock(text=self._system_prompt, cache=True),),
            messages=(LLMMessage(role="user", content=user_content),),
            max_tokens=2048,
            metadata={"part_id": request.part_id},
        )

        # Call the LLM with structured output
        verdict = await call_structured(self._llm, llm_request, JudgeVerdict)
        issues = [self._canonical_issue(issue) for issue in verdict.issues]
        return JudgeVerdict(accept=verdict.accept, issues=issues)

    def _canonical_issue(self, issue: JudgeIssue) -> JudgeIssue:
        # An unrecognized rule cannot establish that the widget passed the checklist.
        severity = self._severity_by_rule.get(issue.check_id, "blocker")
        if _SEVERITY_RANK[issue.severity] >= _SEVERITY_RANK[severity]:
            return issue
        return JudgeIssue(check_id=issue.check_id, severity=severity, message=issue.message, fix_hint=issue.fix_hint)

    def _build_user_content(
        self,
        request: CodegenRequest,
        draft: GeneratedWidget,
        run: SandboxRunResult,
    ) -> tuple[TextPart | ImagePart, ...]:
        """Build the multimodal user message content.

        Includes intent, source, mode, TSX code, parameter sets, and screenshots.
        """
        # Number screenshots: light theme first, last one is first param set in dark theme
        screenshot_count = len(run.screenshots_png_base64)

        # Build the text part with all context
        param_sets = draft.param_sets_for_prompt()
        param_sets_text = "\n".join(f"  Parameter set #{i + 1}:\n{ps}" for i, ps in enumerate(param_sets))

        text = (
            f"<intent>{request.intent}</intent>\n\n"
            f"<source>{request.source_fragment}</source>\n\n"
            f"Mode: {request.mode}\n\n"
            f"<labels>{json.dumps(draft.labels, ensure_ascii=False)}</labels>\n\n"
            f"<code>\n{draft.source_tsx}\n</code>\n\n"
            f"Screenshots: {screenshot_count} total. "
            f"Light-theme renders first; the last screenshot is the first parameter set in dark theme.\n"
            f"Screenshot numbers: #1 through #{screenshot_count}.\n\n"
            f"Parameter sets:\n{param_sets_text}"
        )

        return (TextPart(text=text), *run.images)
