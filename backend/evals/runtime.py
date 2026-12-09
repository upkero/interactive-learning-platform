"""Evaluation-only composition root, with the production pipeline and services."""

from functools import cached_property
from pathlib import Path
from uuid import UUID

from evals.usage_recording import UsageRecordingLLMClient
from src.app.bootstrap.container import ApplicationContainer
from src.app.core.settings.celery import get_celery_settings
from src.app.tasks.dispatcher import CeleryTaskDispatcher


class EvalTaskDispatcher(CeleryTaskDispatcher):
    async def enqueue_finish_pending(self, part_id: UUID) -> None:
        """The eval runner drains pending widgets in the instrumented process."""


class EvalContainer(ApplicationContainer):
    def __init__(self, *, cache: Path, no_cache: bool) -> None:
        self.cache = cache
        self.no_cache = no_cache

    @cached_property
    def task_dispatcher(self) -> EvalTaskDispatcher:
        return EvalTaskDispatcher(get_celery_settings())

    @cached_property
    def main_llm(self) -> UsageRecordingLLMClient:
        return UsageRecordingLLMClient(
            super().main_llm, self.cache, enabled=not self.no_cache, namespace=f"main:{self.llm_settings.base_url}"
        )

    @cached_property
    def cheap_llm(self) -> UsageRecordingLLMClient:
        settings = self.cheap_llm_overrides.resolve(self.llm_settings)
        return UsageRecordingLLMClient(
            super().cheap_llm, self.cache, enabled=not self.no_cache, namespace=f"cheap:{settings.base_url}"
        )

    @cached_property
    def code_description_llm(self) -> UsageRecordingLLMClient | None:
        inner = super().code_description_llm
        if inner is None:
            return None
        return UsageRecordingLLMClient(inner, self.cache, enabled=not self.no_cache, namespace="code-description")
