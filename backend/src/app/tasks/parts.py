"""Celery task entry points for part processing."""

import logging
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded

from src.app.core.settings.solver import get_solver_settings
from src.app.exceptions.tasks import TaskDispatchError
from src.app.tasks.names import FINISH_PENDING_WIDGETS_TASK, PROCESS_PART_TASK
from src.app.tasks.runner import run_async
from src.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name=PROCESS_PART_TASK)  # type: ignore[untyped-decorator]
def process_part(part_id: str) -> None:
    pid = UUID(part_id)
    try:
        run_async(lambda c: c.processing_pipeline.process(pid), part_id=part_id)
    except SoftTimeLimitExceeded:
        run_async(lambda c: c.part_recovery.retry_or_fail(pid, reason="soft_time_limit"), part_id=part_id)
    except Exception:
        logger.exception("part.processing_failed", extra={"part_id": part_id})
        if get_solver_settings().pipeline == "real":
            run_async(lambda c: c.part_recovery.retry_or_fail(pid, reason="pipeline_error"), part_id=part_id)
        else:
            run_async(lambda c: c.part_recovery.fail(pid, reason="pipeline_error"), part_id=part_id)
        raise


@celery_app.task(name=FINISH_PENDING_WIDGETS_TASK)  # type: ignore[untyped-decorator]
def finish_pending_widgets(part_id: str) -> None:
    """Finish the widget slots that missed the first deadline (story 2.7.4)."""
    pid = UUID(part_id)
    try:
        result = run_async(lambda c: c.pending_widget_finisher.finish(pid), part_id=part_id)
        if result.pending:
            # Some slots may still make it with a fresh budget: try them again.
            run_async(lambda c: c.task_dispatcher.enqueue_finish_pending(pid), part_id=part_id)
    except SoftTimeLimitExceeded:
        logger.warning("part.pending_widgets_soft_limit", extra={"part_id": part_id})
    except TaskDispatchError:
        logger.exception("part.enqueue_pending_widgets_failed", extra={"part_id": part_id})
    except Exception:
        logger.exception("part.pending_widgets_failed", extra={"part_id": part_id})
        raise
