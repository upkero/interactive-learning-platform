"""Settings for library normalizer (story 2.8)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class NormalizerSettings(BaseSettings):
    """Settings controlling the weekly library normalization task."""

    similarity: float = Field(
        default=0.9,
        ge=0.0,
        le=1.0,
        description="Cosine similarity threshold for clustering (0.0-1.0).",
    )
    max_group_size: int = Field(
        default=3000,
        ge=1,
        description="Maximum widgets in a (kind, primitive_id, mode) group. Larger groups are skipped with a warning.",
    )
    dry_run: bool = Field(
        default=True,
        description="If true, perform all steps except DB writes. Decisions are still logged to grasp.decisions.",
    )

    model_config = SettingsConfigDict(env_prefix="NORMALIZER_", env_file=".env", extra="ignore")


@lru_cache(maxsize=1)
def get_normalizer_settings() -> NormalizerSettings:
    """Get cached normalizer settings."""
    return NormalizerSettings()
