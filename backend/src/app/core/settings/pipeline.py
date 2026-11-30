"""Pipeline settings (story 2.7)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.app.core.settings.celery import TASK_SOFT_TIME_LIMIT_SECONDS

_PUBLICATION_RESERVE_SECONDS = 45
_MAX_WIDGET_DEADLINE_SECONDS = TASK_SOFT_TIME_LIMIT_SECONDS - _PUBLICATION_RESERVE_SECONDS


class PipelineSettings(BaseSettings):
    """Settings for the part processing pipeline."""

    widget_deadline_seconds: int = Field(
        default=_MAX_WIDGET_DEADLINE_SECONDS,
        ge=1,
        le=_MAX_WIDGET_DEADLINE_SECONDS,
        description="Overall deadline for widget/quiz resolution per part (seconds).",
    )
    max_concurrency: int = Field(
        default=6,
        ge=1,
        le=32,
        description="Maximum concurrent widget/quiz resolutions.",
    )
    pending_retry_limit: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Max retries for pending widgets before giving up (2.7.4).",
    )

    model_config = SettingsConfigDict(
        env_prefix="PIPELINE_",
        env_file=".env",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_pipeline_settings() -> PipelineSettings:
    return PipelineSettings()


__all__ = ["PipelineSettings", "get_pipeline_settings"]
