import os
from collections.abc import Iterator

import pytest

from src.app.core.settings.smtp import get_smtp_settings

# Default environment variables for the test run. They are applied only
# when the variable is not already set, so CI keeps full control.
os.environ.setdefault("AUTH_JWT_SECRET", "test-secret-key-must-be-at-least-32-chars-long")
os.environ.setdefault("DB_URL", "postgresql+asyncpg://grasp:grasp@localhost:5432/grasp_test")
os.environ.setdefault("CELERY_BROKER_URL", "redis://localhost:6379/0")
os.environ.setdefault("RATE_LIMIT_STORAGE_URI", "memory://")
# SeedSettings has no default password on purpose; tests only need it to load.
os.environ.setdefault("SEED_PASSWORD", "test-seed-password")


@pytest.fixture(autouse=True)
def _fresh_smtp_settings() -> Iterator[None]:
    """Give every test the SMTP settings of its own environment.

    The settings are cached per process. A test that switches SMTP on
    (the worker test) would otherwise leave the cached pair in place and
    every later test that builds the app would fail the SMTP validation.
    """
    get_smtp_settings.cache_clear()
    yield
    get_smtp_settings.cache_clear()


@pytest.fixture
def broker_url() -> str:
    """Isolated Redis broker for worker integration tests; never a shared one."""
    broker = os.environ.get("TEST_CELERY_BROKER_URL")
    if not broker:
        if os.environ.get("CI"):
            pytest.fail("TEST_CELERY_BROKER_URL is required in CI")
        pytest.skip("TEST_CELERY_BROKER_URL must point to an isolated Redis broker")
    return broker
