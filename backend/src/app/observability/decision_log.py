"""Decision events and metrics for the learning pipeline."""

import logging
from collections.abc import Sequence
from typing import Literal

from src.app.contracts.observability.part_summary import PartSummary
from src.app.contracts.solver.degradation import Degradation
from src.app.core.log_context import get_log_context
from src.app.interfaces.observability.metrics_collector import MetricsCollector

ResolverDecision = Literal["reused", "configured", "generated", "fallback"]


class DecisionLog:
    def __init__(self, *, metrics: MetricsCollector, logger: logging.Logger | None = None) -> None:
        self._metrics = metrics
        self._logger = logger or logging.getLogger("grasp.decisions")

    def part_summary(self, summary: PartSummary) -> None:
        self._logger.info("Part summary.", extra={"event": "part.summary", **summary.to_dict()})

    def main_pass_first_draft(
        self, *, prompt_version: str, violation_count: int, alternation_violation_count: int
    ) -> None:
        self._logger.info(
            "Main pass checked the first schema-valid draft.",
            extra={
                "event": "main_pass.first_draft_checked",
                "prompt_version": prompt_version,
                "violation_count": violation_count,
                "alternation_violation_count": alternation_violation_count,
            },
        )

    def widget_excluded(self, *, widget_id: str, reporters: int, threshold: int) -> None:
        self._metrics.increment_counter("widgets.excluded")
        self._logger.info(
            "Widget excluded.",
            extra={"event": "widget.excluded", "widget_id": widget_id, "reporters": reporters, "threshold": threshold},
        )

    def resolver_decision(
        self,
        *,
        directive_ref: str,
        decision: ResolverDecision,
        widget_id: str | None,
        candidates: list[tuple[str, float]],
        reason: str,
        duration_ms: int,
        part_id: str | None = None,
        degradations: Sequence[Degradation] = (),
        issues: Sequence[str] = (),
        deduplicated: bool = False,
    ) -> None:
        """Write the resolver decision event and its Prometheus counter.

        The counter is named ``resolver.decisions`` and reaches Prometheus as
        ``resolver_decisions_total{decision}`` with exactly the four decision
        values of story 2.4.
        """
        self._metrics.increment_counter("resolver.decisions", labels={"decision": decision})
        self._logger.info(
            "Resolver decision.",
            extra={
                "event": "resolver.decision",
                "part_id": part_id,
                "directive_ref": directive_ref,
                "decision": decision,
                "widget_id": widget_id,
                "candidates": [{"id": item, "distance": round(distance, 4)} for item, distance in candidates],
                "reason": reason[:500],
                "duration_ms": duration_ms,
                "deduplicated": deduplicated,
                "issues": list(issues)[:10],
                "degradations": [
                    {"stage": item.stage, "reason": item.reason, "fallback": item.fallback} for item in degradations
                ],
            },
        )

    def judge_verdict(
        self, *, widget_ref: str, synthesis_id: str, attempt: int, accepted: bool, issues: list[str]
    ) -> None:
        self._metrics.increment_counter(
            "judge.verdicts", labels={"accepted": str(accepted).lower(), "attempt": str(attempt)}
        )
        self._logger.info(
            "Judge verdict.",
            extra={
                "event": "judge.verdict",
                "widget_ref": widget_ref,
                "synthesis_id": synthesis_id,
                "attempt": attempt,
                "accepted": accepted,
                "issues": issues[:10],
            },
        )

    def quiz_check(
        self,
        *,
        quiz_key: str,
        quiz_type: str,
        outcome: Literal["kept", "rewritten", "dropped"],
        reason: str,
        prompt_version: str,
        document_id: str | None = None,
        part_id: str | None = None,
    ) -> None:
        context = get_log_context()
        self._metrics.increment_counter("quiz.generated", labels={"type": quiz_type, "outcome": outcome})
        self._logger.info(
            "Quiz check.",
            extra={
                "event": "quiz.check",
                "quiz_key": quiz_key,
                "document_id": document_id or context.get("document_id", "-"),
                "part_id": part_id or context.get("part_id", "-"),
                "prompt_version": prompt_version,
                "type": quiz_type,
                "outcome": outcome,
                "reason": reason[:500],
            },
        )

    def quiz_outcome(
        self,
        *,
        directive_ref: str,
        quiz_type: str,
        status: Literal["ready", "dropped"],
        drop_reason: str | None,
    ) -> None:
        reason, _, detail = (drop_reason or "").partition(": ")
        self._logger.info(
            "Quiz directive resolved.",
            extra={
                "event": "quiz.outcome",
                "directive_ref": directive_ref,
                "type": quiz_type,
                "status": status,
                "drop_reason": reason or None,
                "drop_detail": detail[:500] or None,
            },
        )

    def library_merge(
        self,
        *,
        canonical_id: str | None,
        merged_ids: list[str],
        rejected_ids: list[str],
        reason: str,
        dry_run: bool,
    ) -> None:
        outcome = "merged" if canonical_id else "rejected"
        self._metrics.increment_counter("library.merges", labels={"outcome": outcome})
        self._logger.info(
            "Library merge.",
            extra={
                "event": "library.merge",
                "canonical_id": canonical_id,
                "merged_ids": merged_ids,
                "rejected_ids": rejected_ids,
                "reason": reason[:500],
                "dry_run": dry_run,
            },
        )
