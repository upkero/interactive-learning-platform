"""Redis lock acceptance tests for story 2.8 library normalization.

Covers acceptance criteria from 05_Epic_2_Solver.md:
- 4560-4561 (acceptance criteria: two concurrent runs, second exits due to Redis lock)
"""

import asyncio
import time

import pytest

from src.app.core.settings.normalizer import NormalizerSettings
from src.app.observability.decision_log import DecisionLog
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.library.library_normalizer import LibraryNormalizer
from src.app.services.solver.library.redis_lock import RedisLockClient
from src.app.tasks.maintenance import NormalizerRunner, run_normalize_library
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.library.normalization_helpers import (
    DynamicFakeLLMClient,
    _build_merge_decision_for_cluster,
    _get_redis_url,
    _get_seed_candidates,
    _seed_library,
    _wait_for,
)
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


class SlowNormalizer:
    """A normalizer that holds the lock for a while by waiting on an event."""

    def __init__(self, normalizer: "LibraryNormalizer", hold_event: asyncio.Event, done_event: asyncio.Event) -> None:
        self._normalizer = normalizer
        self._hold_event = hold_event
        self._done_event = done_event
        self.call_count = 0

    async def run(self) -> object:
        self.call_count += 1
        # Wait for the hold event to be set (simulating long work)
        await self._hold_event.wait()
        # Actually run the normalizer
        result = await self._normalizer.run()
        # Signal done
        self._done_event.set()
        return result


class NormalizerContainerStub:
    """Test container for run_normalize_library matching NormalizerContainer protocol."""

    def __init__(self, redis_client: "RedisLockClient", normalizer_runner: NormalizerRunner) -> None:
        self._redis_client = redis_client
        self._normalizer_runner = normalizer_runner

    @property
    def redis_client(self) -> "RedisLockClient":
        return self._redis_client

    @property
    def library_normalizer(self) -> NormalizerRunner:
        return self._normalizer_runner


async def test_c4_concurrent_runs_second_exits_due_to_redis_lock(
    session_factory: SessionFactory, ledger: QuotaLedger
) -> None:
    """05_Epic_2_Solver.md:4560-4561 — Two concurrent runs: second exits immediately
    due to Redis lock, does not call normalizer.
    """
    import redis.asyncio as redis

    # Arrange: seed the library
    await _seed_library(session_factory, ledger, fake_embeddings=True)

    # Use Redis URL from environment
    redis_url = _get_redis_url()
    redis_client = redis.Redis.from_url(redis_url)

    # Ensure lock key is clean before test
    await redis_client.delete("lock:normalize_library")

    # Create a normalizer that will wait on an event

    metrics = RecordingMetricsCollector()
    decisions = DecisionLog(metrics=metrics)
    settings = NormalizerSettings(similarity=0.9, max_group_size=3000, dry_run=False)

    normalizer = LibraryNormalizer(
        session_factory=session_factory,
        repository_factory=WidgetLibraryRepository,
        llm=DynamicFakeLLMClient(),  # Will be set up per run
        settings=settings,
        metrics=metrics,
        decisions=decisions,
    )

    hold_event = asyncio.Event()
    done_event = asyncio.Event()

    slow_normalizer = SlowNormalizer(normalizer, hold_event, done_event)

    container = NormalizerContainerStub(redis_client, slow_normalizer)

    # Set up LLM to confirm the merge
    candidates = await _get_seed_candidates(session_factory)
    cluster_widgets = candidates  # Use all candidates for the lock test
    cluster_widgets.sort(key=lambda w: w.usage_count, reverse=True)
    canonical = cluster_widgets[0]

    decision = _build_merge_decision_for_cluster(cluster_widgets, canonical)

    # First run: set up LLM and start it (it will wait on hold_event)
    dynamic_llm1 = DynamicFakeLLMClient()
    dynamic_llm1.set_response_factory(lambda _: decision)
    # Create a new normalizer with the LLM for the first run
    normalizer1 = LibraryNormalizer(
        session_factory=session_factory,
        repository_factory=WidgetLibraryRepository,
        llm=dynamic_llm1,
        settings=settings,
        metrics=metrics,
        decisions=decisions,
    )
    slow_normalizer._normalizer = normalizer1

    # Start first run in background
    first_task = asyncio.create_task(run_normalize_library(container))

    # Wait for lock to be acquired (polling with timeout)
    async def _check_lock_acquired() -> bool:
        value = await redis_client.get("lock:normalize_library")
        return value is not None

    await _wait_for(_check_lock_acquired, max_wait=5.0)

    # Verify lock is held
    lock_value = await redis_client.get("lock:normalize_library")
    assert lock_value is not None, "Lock should be held by first run"

    # Second run: start it while first holds the lock
    dynamic_llm2 = DynamicFakeLLMClient()
    dynamic_llm2.set_response_factory(lambda _: decision)

    # Create a second normalizer for the second run
    metrics2 = RecordingMetricsCollector()
    decisions2 = DecisionLog(metrics=metrics2)
    normalizer2 = LibraryNormalizer(
        session_factory=session_factory,
        repository_factory=WidgetLibraryRepository,
        llm=dynamic_llm2,
        settings=settings,
        metrics=metrics2,
        decisions=decisions2,
    )

    container2 = NormalizerContainerStub(redis_client, normalizer2)

    # Time the second run - it should return quickly
    start_time = time.perf_counter()
    await run_normalize_library(container2)
    elapsed = time.perf_counter() - start_time

    # Second run should return quickly (< 1 second) due to lock
    assert elapsed < 1.0, f"Second run took {elapsed:.2f}s, should be < 1s due to lock"

    # Second run should NOT have called the normalizer (no decisions logged)
    # Check metrics - should have no library.merges
    merge_counters2 = metrics2.counters_named("library.merges")
    assert len(merge_counters2) == 0, "Second run should not have logged any merge decisions"

    # Now release the first run
    hold_event.set()
    await done_event.wait()
    await first_task

    # After first run completes, lock should be released (polling with timeout)
    async def _check_lock_released() -> bool:
        value = await redis_client.get("lock:normalize_library")
        return value is None

    await _wait_for(_check_lock_released, max_wait=5.0)

    # Verify lock is released
    lock_value = await redis_client.get("lock:normalize_library")
    assert lock_value is None, "Lock should be released after first run completes"

    # Cleanup
    await redis_client.delete("lock:normalize_library")
    await redis_client.aclose()
