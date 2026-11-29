"""Embedding settings (story 2.3).

The provider is a deployment choice: ``bge_m3`` runs locally on CPU and is
the default, ``voyage`` calls the paid API. Both produce 1024-dimensional
vectors, so one pgvector column serves either model.

The cache lives in a separate Redis database (``/3`` by default) so that
flushing it cannot touch the Celery broker, progress streams, or rate-limit
counters. The model name and revision are part of every cache key; switching
providers or model revisions does not require a cache flush, only
``python -m src.cli reembed-descriptions`` for the table.
"""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EmbeddingsProvider = Literal["bge_m3", "voyage"]
BGE_M3_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"


class EmbeddingsModelSettings(BaseSettings):
    provider: EmbeddingsProvider = Field(
        default="bge_m3",
        description="Embedding model: bge_m3 (local, CPU) or voyage (API).",
    )
    revision: str = Field(
        default=BGE_M3_REVISION,
        min_length=1,
        description="Pinned model revision used for BGE-M3 weights and embedding cache isolation.",
    )

    model_config = SettingsConfigDict(env_prefix="EMBEDDINGS_", env_file=".env", extra="ignore", populate_by_name=True)


class EmbeddingsPlanSettings(EmbeddingsModelSettings):
    """Embedding configuration that is safe to load without paid-provider credentials."""


class EmbeddingsSettings(EmbeddingsModelSettings):
    device: str = Field(default="cpu", description="Torch device for the local model.")
    batch_size: int = Field(default=32, ge=1, description="Texts per embedder call.")
    cache_ttl_days: int = Field(default=30, ge=1, description="Lifetime of one cached vector.")
    cache_redis_url: str = Field(
        default="redis://localhost:6379/3",
        description="Redis database for the embedding cache (not the broker or rate-limit storage).",
    )
    cache_socket_connect_timeout_seconds: float = Field(
        default=3.0,
        gt=0,
        allow_inf_nan=False,
        validation_alias="EMBEDDINGS_CACHE_SOCKET_CONNECT_TIMEOUT",
        description=(
            "TCP connect timeout for the embedding cache Redis client. "
            "Default 3.0 s accounts for DNS + IPv6 fallback on localhost "
            "(first resolve is ::1, Docker publishes on IPv4; 2.05 s observed)."
        ),
    )
    cache_socket_timeout_seconds: float = Field(
        default=1.0,
        gt=0,
        allow_inf_nan=False,
        validation_alias="EMBEDDINGS_CACHE_SOCKET_TIMEOUT",
        description=(
            "Read/write timeout for the embedding cache Redis client. "
            "Default 1.0 s catches a silent server (TCP accepted, no reply). "
            "Total wait per op ~ connect + read (no retries)."
        ),
    )
    voyage_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="VOYAGE_API_KEY",
        description="Voyage API key; required only for the voyage provider.",
    )

    @property
    def cache_ttl_seconds(self) -> int:
        return self.cache_ttl_days * 24 * 3600

    @model_validator(mode="after")
    def validate_voyage_key(self) -> Self:
        if self.provider == "voyage" and (self.voyage_api_key is None or not self.voyage_api_key.get_secret_value()):
            raise ValueError("VOYAGE_API_KEY is required when EMBEDDINGS_PROVIDER=voyage")
        return self

    model_config = SettingsConfigDict(env_prefix="EMBEDDINGS_", env_file=".env", extra="ignore", populate_by_name=True)


@lru_cache(maxsize=1)
def get_embeddings_plan_settings() -> EmbeddingsPlanSettings:
    return EmbeddingsPlanSettings()


@lru_cache(maxsize=1)
def get_embeddings_settings() -> EmbeddingsSettings:
    return EmbeddingsSettings()
