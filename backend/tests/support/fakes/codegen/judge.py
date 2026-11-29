"""Fake judge for the codegen loop tests."""

from __future__ import annotations

from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.services.solver.codegen.schemas import GeneratedWidget, JudgeVerdict


class FakeJudge:
    """Fake judge: queues the verdicts returned by each evaluate() call."""

    def __init__(self) -> None:
        self._verdicts: list[JudgeVerdict | Exception] = []

    def queue_verdict(self, verdict: JudgeVerdict | Exception) -> None:
        """Add a verdict to the queue."""
        self._verdicts.append(verdict)

    async def evaluate(
        self,
        request: CodegenRequest,
        draft: GeneratedWidget,
        run: SandboxRunResult,
    ) -> JudgeVerdict:
        if not self._verdicts:
            raise AssertionError("FakeJudge: no scripted verdicts left")
        item = self._verdicts.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
