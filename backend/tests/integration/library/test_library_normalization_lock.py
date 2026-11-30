"""Competing weekly jobs exercise the production lock on real Redis."""

import asyncio

import pytest
import redis.asyncio as redis

from src.app.core.settings.normalizer import NormalizerSettings
from src.app.observability.decision_log import DecisionLog
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.library.library_normalizer import LibraryNormalizer, NormalizationReport
from src.app.services.solver.library.redis_lock import LOCK_KEY, RedisLockClient
from src.app.tasks.maintenance import NormalizerRunner, run_normalize_library
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.library.normalization_helpers import (
    DynamicFakeLLMClient,
    _build_merge_decision_for_cluster,
    _find_key_terms_pair,
    _get_redis_url,
    _get_seed_candidates,
    _seed_library,
)
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


class _WaitingNormalizer:
    def __init__(self, normalizer: LibraryNormalizer) -> None:
        self._normalizer = normalizer
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0
        self.result: NormalizationReport | None = None

    async def run(self) -> None:
        self.calls += 1
        self.entered.set()
        await self.release.wait()
        self.result = await self._normalizer.run()


class _NormalizerContainer:
    def __init__(self, redis_client: RedisLockClient, normalizer: NormalizerRunner) -> None:
        self.redis_client = redis_client
        self.library_normalizer = normalizer


async def test_c4_concurrent_runs_second_exits_due_to_redis_lock(
    session_factory: SessionFactory, ledger: QuotaLedger
) -> None:
    await _seed_library(session_factory, ledger)
    canonical, duplicate = _find_key_terms_pair(await _get_seed_candidates(session_factory))
    decision = _build_merge_decision_for_cluster([canonical, duplicate], canonical)
    llm = DynamicFakeLLMClient()
    llm.set_response_factory(lambda _: decision)
    metrics = RecordingMetricsCollector()
    runner = _WaitingNormalizer(
        LibraryNormalizer(
            session_factory=session_factory,
            repository_factory=WidgetLibraryRepository,
            llm=llm,
            settings=NormalizerSettings(dry_run=False),
            metrics=metrics,
            decisions=DecisionLog(metrics=metrics),
        )
    )

    redis_url = _get_redis_url()
    async with redis.Redis.from_url(redis_url) as owner, redis.Redis.from_url(redis_url) as competitor:
        first_run = asyncio.create_task(run_normalize_library(_NormalizerContainer(owner, runner)))
        try:
            await asyncio.wait_for(runner.entered.wait(), timeout=5)
            assert await competitor.get(LOCK_KEY) is not None
            assert 0 < await competitor.ttl(LOCK_KEY) <= 3600

            await asyncio.wait_for(run_normalize_library(_NormalizerContainer(competitor, runner)), timeout=1)
            assert runner.calls == 1
            assert await competitor.get(LOCK_KEY) is not None
        finally:
            runner.release.set()
            await asyncio.wait_for(first_run, timeout=5)

        assert await competitor.get(LOCK_KEY) is None
        assert runner.result is not None and runner.result.merged == 1
        assert len(llm.requests) == 1
