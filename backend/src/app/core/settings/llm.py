"""LLM profiles for main, cheap and optional code-widget description calls.

Everything not set in the cheap profile is taken from the main one
(CheapLLMSettings.resolve(fallback), like QueryPreprocessingLLMSettings in
faq-assistant). The default is local Ollama; production sets anthropic in
.env.
"""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProvider = Literal["anthropic", "openai_compatible", "ollama"]

# Providers that talk to a paid hosted API and therefore cannot work without
# a key. "ollama" is the local no-key setup.
_PROVIDERS_REQUIRING_KEY = ("anthropic", "openai_compatible")


class LLMSettings(BaseSettings):
    provider: LLMProvider = Field(default="ollama", description="Main LLM provider.")
    api_key: SecretStr | None = Field(default=None, description="Provider API key.")
    model: str = Field(default="llama3.2", min_length=1, description="Main model.")
    base_url: str | None = Field(
        default=None,
        description=(
            "Base URL override for the configured provider. For the Anthropic Messages API "
            "through OpenRouter, use https://openrouter.ai/api."
        ),
    )
    timeout_seconds: float = Field(default=120.0, gt=0.0, description="Per-request timeout in seconds.")
    max_retries: int = Field(default=2, ge=0, description="Network/429 retries the provider SDK performs itself.")

    @model_validator(mode="after")
    def validate_provider_requirements(self) -> Self:
        if self.provider in _PROVIDERS_REQUIRING_KEY and not self.api_key:
            raise ValueError(f"api_key is required for provider '{self.provider}'")
        return self

    model_config = SettingsConfigDict(
        env_prefix="LLM_",
        env_file=".env",
        extra="ignore",
    )


class _LLMProfileOverrides(BaseSettings):
    """Optional settings that can be layered over an existing LLM profile."""

    provider: LLMProvider | None = None
    api_key: SecretStr | None = None
    model: str | None = Field(default=None, min_length=1)
    base_url: str | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.0, description="Per-request timeout override, seconds.")
    max_retries: int | None = Field(default=None, ge=0, description="SDK network/429 retries override.")

    def _resolve(self, fallback: LLMSettings, *, inherit_api_key: bool) -> LLMSettings:
        provider_changed = self.provider is not None and self.provider != fallback.provider
        api_key = self.api_key
        base_url = self.base_url
        if not provider_changed:
            if api_key is None and inherit_api_key:
                api_key = fallback.api_key
            if base_url is None:
                base_url = fallback.base_url

        return LLMSettings(
            provider=self.provider or fallback.provider,
            model=self.model or fallback.model,
            api_key=api_key,
            base_url=base_url,
            timeout_seconds=(self.timeout_seconds if self.timeout_seconds is not None else fallback.timeout_seconds),
            max_retries=self.max_retries if self.max_retries is not None else fallback.max_retries,
        )


class CheapLLMSettings(_LLMProfileOverrides):
    """Overrides for the cheap model. Credentials and URL stay with their provider."""

    def resolve(self, fallback: LLMSettings) -> LLMSettings:
        return self._resolve(fallback, inherit_api_key=True)

    model_config = SettingsConfigDict(
        env_prefix="LLM_CHEAP_",
        env_file=".env",
        extra="ignore",
    )


class CodeDescriptionLLMSettings(_LLMProfileOverrides):
    """Opt in to a model with image input and structured output for code widgets."""

    def resolve(self, fallback: LLMSettings) -> LLMSettings | None:
        """An explicit model enables the profile. Credentials stay with their endpoint."""
        if self.model is None:
            return None
        return self._resolve(
            fallback,
            inherit_api_key=self.base_url is None or self.base_url == fallback.base_url,
        )

    model_config = SettingsConfigDict(env_prefix="LLM_CODE_DESCRIBE_", env_file=".env", extra="ignore")


@lru_cache(maxsize=1)
def get_llm_settings() -> LLMSettings:
    return LLMSettings()


@lru_cache(maxsize=1)
def get_cheap_llm_settings() -> CheapLLMSettings:
    return CheapLLMSettings()


@lru_cache(maxsize=1)
def get_code_description_llm_settings() -> CodeDescriptionLLMSettings:
    return CodeDescriptionLLMSettings()
