"""Validate the available resolution budget before starting a worker."""

import pytest
from pydantic import ValidationError

from src.app.core.settings.celery import TASK_SOFT_TIME_LIMIT_SECONDS
from src.app.core.settings.pipeline import PipelineSettings

pytestmark = pytest.mark.unit


def test_resolution_deadline_reserves_time_for_publication(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PIPELINE_WIDGET_DEADLINE_SECONDS", raising=False)

    maximum = TASK_SOFT_TIME_LIMIT_SECONDS - 45
    assert maximum == 255
    assert PipelineSettings(_env_file=None).widget_deadline_seconds == maximum

    monkeypatch.setenv("PIPELINE_WIDGET_DEADLINE_SECONDS", str(maximum + 1))
    with pytest.raises(ValidationError, match="widget_deadline_seconds"):
        PipelineSettings(_env_file=None)
