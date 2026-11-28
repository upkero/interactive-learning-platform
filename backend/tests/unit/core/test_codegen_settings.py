"""Unit tests for codegen settings (story 2.5)."""

import pytest
from pydantic import ValidationError

from src.app.core.settings.codegen import CodegenSettings, get_codegen_settings

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "CODEGEN_MAX_ATTEMPTS",
        "CODEGEN_MAX_SOURCE_BYTES",
    ):
        monkeypatch.delenv(name, raising=False)


def test_default_attempts_is_three() -> None:
    settings = CodegenSettings(_env_file=None)
    assert settings.max_attempts == 3


def test_default_max_source_bytes_is_20ki() -> None:
    settings = CodegenSettings(_env_file=None)
    assert settings.max_source_bytes == 20_480


def test_max_attempts_cannot_be_less_than_one() -> None:
    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        CodegenSettings(max_attempts=0, _env_file=None)


def test_max_attempts_cannot_be_greater_than_three() -> None:
    with pytest.raises(ValidationError, match="less than or equal to 3"):
        CodegenSettings(max_attempts=4, _env_file=None)


def test_max_source_bytes_cannot_be_less_than_one() -> None:
    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        CodegenSettings(max_source_bytes=0, _env_file=None)


def test_environment_override_max_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEGEN_MAX_ATTEMPTS", "2")
    settings = CodegenSettings(_env_file=None)
    assert settings.max_attempts == 2


def test_environment_override_max_source_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEGEN_MAX_SOURCE_BYTES", "40960")
    settings = CodegenSettings(_env_file=None)
    assert settings.max_source_bytes == 40960


def test_get_codegen_settings_returns_cached_instance() -> None:
    settings1 = get_codegen_settings()
    settings2 = get_codegen_settings()
    assert settings1 is settings2


def test_get_codegen_settings_caches_after_creation() -> None:
    get_codegen_settings.cache_clear()
    original_settings = get_codegen_settings()

    # Calling again should return the same cached instance
    cached_settings = get_codegen_settings()
    assert cached_settings is original_settings


def test_max_attempts_boundary_one_is_allowed() -> None:
    settings = CodegenSettings(max_attempts=1, _env_file=None)
    assert settings.max_attempts == 1


def test_max_attempts_boundary_three_is_allowed() -> None:
    settings = CodegenSettings(max_attempts=3, _env_file=None)
    assert settings.max_attempts == 3
