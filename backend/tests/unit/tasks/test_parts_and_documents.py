import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.app.tasks import parts
from src.app.tasks.documents import parse_document
from src.app.tasks.names import PARSE_DOCUMENT_TASK
from src.worker import celery_app

pytestmark = pytest.mark.unit


def test_parse_task_has_contract_and_limits() -> None:
    assert parse_document.name == PARSE_DOCUMENT_TASK
    assert parse_document.soft_time_limit == 600 and parse_document.time_limit == 660
    assert celery_app.conf.task_routes[PARSE_DOCUMENT_TASK]["queue"] == "parts.high"


def test_real_pipeline_is_available_once_the_resolver_is_integrated() -> None:
    """With the resolver of story 2.4 the real pipeline starts the worker.

    Without the resolver the switch only accepts "stub", so the worker of
    the branch of story 2.7 alone refuses to start on "real".
    """
    result = subprocess.run(
        [sys.executable, "-c", "import src.worker"],
        env={**os.environ, "SOLVER_PIPELINE": "real"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_unknown_pipeline_is_rejected_before_worker_starts() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import src.worker"],
        env={**os.environ, "SOLVER_PIPELINE": "unknown"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "pipeline" in result.stderr


@pytest.mark.parametrize(("pipeline", "recovery_method"), [("real", "retry_or_fail"), ("stub", "fail")])
def test_pipeline_error_uses_recovery_policy(
    monkeypatch: pytest.MonkeyPatch, pipeline: str, recovery_method: str
) -> None:
    import asyncio

    part_id = uuid4()
    failure = AsyncMock()
    calls = 0

    def runner(fn: object, **context: str) -> None:
        nonlocal calls
        calls += 1
        assert context["part_id"] == str(part_id)
        if calls == 1:
            raise RuntimeError("solver failed")
        assert callable(fn)
        asyncio.run(fn(SimpleNamespace(part_recovery=SimpleNamespace(**{recovery_method: failure}))))

    monkeypatch.setattr(parts, "run_async", runner)
    monkeypatch.setattr(parts, "get_solver_settings", lambda: SimpleNamespace(pipeline=pipeline))
    with pytest.raises(RuntimeError, match="solver failed"):
        parts.process_part.run(str(part_id))
    failure.assert_awaited_once_with(part_id, reason="pipeline_error")


def test_finish_pending_widgets_queues_another_try_when_slots_stay_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    part_id = uuid4()
    enqueue = AsyncMock()
    calls = 0

    def runner(fn: object, **context: str) -> object:
        nonlocal calls
        calls += 1
        assert context["part_id"] == str(part_id)
        assert callable(fn)
        container = SimpleNamespace(
            pending_widget_finisher=SimpleNamespace(finish=AsyncMock(return_value=SimpleNamespace(pending=2))),
            task_dispatcher=SimpleNamespace(enqueue_finish_pending=enqueue),
        )
        return asyncio.run(fn(container))

    monkeypatch.setattr(parts, "run_async", runner)
    parts.finish_pending_widgets.run(str(part_id))

    assert calls == 2
    enqueue.assert_awaited_once_with(part_id)


def test_finish_pending_widgets_does_not_requeue_when_everything_is_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    part_id = uuid4()
    enqueue = AsyncMock()
    calls = 0

    def runner(fn: object, **context: str) -> object:
        nonlocal calls
        calls += 1
        assert callable(fn)
        container = SimpleNamespace(
            pending_widget_finisher=SimpleNamespace(finish=AsyncMock(return_value=SimpleNamespace(pending=0))),
            task_dispatcher=SimpleNamespace(enqueue_finish_pending=enqueue),
        )
        return asyncio.run(fn(container))

    monkeypatch.setattr(parts, "run_async", runner)
    parts.finish_pending_widgets.run(str(part_id))

    assert calls == 1
    enqueue.assert_not_awaited()
