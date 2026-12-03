from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_KEY_TERMS = 5
MAX_KEY_TERMS = 15


class SolverSettings(BaseSettings):
    """Limits of the solver steps of the part pipeline."""

    pipeline: Literal["stub", "real"] = Field(
        default="stub",
        description=(
            "Part pipeline: the stub publishes the sample page, the real one "
            "runs the stages of the stories 2.2, 2.4 and 2.6."
        ),
    )
    synth_enabled: bool = Field(
        default=False,
        description="Enable code synthesis through the story 1.11 sandbox.",
    )
    main_pass_max_tokens: int = Field(
        default=16000,
        ge=1,
        description=(
            "Max output tokens of one main-pass request. The pass rewrites a whole "
            "part, so this is above the LLMRequest default (story 2.2)."
        ),
    )
    max_widgets_per_part: int = Field(
        default=6,
        ge=0,
        description="Widget directives allowed in one part; also rendered into the prompt.",
    )
    max_quizzes_per_part: int = Field(
        default=5,
        ge=0,
        description="Quiz directives allowed in one part; also rendered into the prompt.",
    )
    main_pass_min_key_terms: int = Field(
        default=MIN_KEY_TERMS,
        ge=MIN_KEY_TERMS,
        le=MIN_KEY_TERMS,
        description="Lower bound of key terms per part; rendered into the prompt (story 2.2).",
    )
    main_pass_max_key_terms: int = Field(
        default=MAX_KEY_TERMS,
        ge=MAX_KEY_TERMS,
        le=MAX_KEY_TERMS,
        description="Upper bound of key terms per part; rendered into the prompt (story 2.2).",
    )
    search_overfetch: int = Field(
        default=40,
        ge=1,
        le=1000,
        description=(
            "Descriptions taken from HNSW before DISTINCT ON (story 2.3). "
            "Upper bound matches pgvector's hnsw.ef_search range (1..1000). "
            "The repository uses max(100, overfetch) so values above 100 increase ef_search."
        ),
    )
    search_max_distance: float = Field(
        default=0.4449,
        ge=0.0,
        le=2.0,
        description="Cosine-distance cutoff calibrated for BGE-M3 (2.3.1). Override for a different model.",
    )

    model_config = SettingsConfigDict(env_prefix="SOLVER_", env_file=".env", extra="ignore")


@lru_cache(maxsize=1)
def get_solver_settings() -> SolverSettings:
    return SolverSettings()
