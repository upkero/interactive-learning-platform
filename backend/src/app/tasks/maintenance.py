"""Short periodic maintenance tasks."""

import logging
from typing import Protocol, cast

from src.app.services.solver.library.redis_lock import RedisLock, RedisLockClient
from src.app.tasks.names import NORMALIZE_LIBRARY_TASK, WATCHDOG_TICK_TASK
from src.app.tasks.runner import run_async
from src.worker import celery_app

logger = logging.getLogger(__name__)


class NormalizerRunner(Protocol):
    """Protocol for the library normalizer."""

    async def run(self) -> object: ...


class NormalizerContainer(Protocol):
    """Minimal container interface required by run_normalize_library."""

    @property
    def redis_client(self) -> RedisLockClient: ...

    @property
    def library_normalizer(self) -> NormalizerRunner: ...


@celery_app.task(name=WATCHDOG_TICK_TASK)  # type: ignore[untyped-decorator]
def watchdog_tick() -> None:
    run_async(lambda c: c.watchdog.tick())


async def run_normalize_library(container: NormalizerContainer) -> None:
    redis = container.redis_client
    lock = RedisLock(redis)
    acquired = await lock.acquire()
    if not acquired:
        logger.info("normalize_library_skipped_lock_held")
        return
    try:
        await container.library_normalizer.run()
    finally:
        await lock.release()


@celery_app.task(name=NORMALIZE_LIBRARY_TASK)  # type: ignore[untyped-decorator]
def normalize_library() -> None:
    run_async(lambda c: run_normalize_library(cast(NormalizerContainer, c)))
