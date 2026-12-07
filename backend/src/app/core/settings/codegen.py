"""Code generation settings for story 2.5 component synthesis."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class CodegenSettings(BaseSettings):
    """Settings for format, retry limits, and source size."""

    max_attempts: int = Field(
        default=3,
        ge=1,
        le=3,
        description="Maximum number of generation attempts before giving up (default 3, calibrated for story 2.5).",
    )
    max_source_bytes: int = Field(
        default=20_480,  # 20 KiB
        ge=1,
        description="Maximum source code size in bytes to generate per attempt (default 20 KiB).",
    )
    widget_format: Literal["react-esm", "grasp-json"] = Field(
        default="react-esm",
        description="Switch to grasp-json after deploying declarative rendering and storage.",
    )

    model_config = SettingsConfigDict(
        env_prefix="CODEGEN_",
        env_file=".env",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_codegen_settings() -> CodegenSettings:
    """Return cached CodegenSettings instance."""
    return CodegenSettings()
