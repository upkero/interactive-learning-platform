"""Unit tests for NormalizerSettings."""

import pytest
from pydantic import ValidationError

from src.app.core.settings.normalizer import NormalizerSettings, get_normalizer_settings

pytestmark = pytest.mark.unit


def test_normalizer_settings_defaults() -> None:
    """Test default values."""
    settings = NormalizerSettings()
    assert settings.similarity == 0.9
    assert settings.max_group_size == 3000
    assert settings.dry_run is True


def test_normalizer_settings_validation_similarity_in_range() -> None:
    """Test similarity validation 0..1."""
    # Valid boundaries
    NormalizerSettings(similarity=0.0)
    NormalizerSettings(similarity=1.0)
    NormalizerSettings(similarity=0.5)

    # Invalid: below 0
    with pytest.raises(ValidationError, match="greater than or equal to 0"):
        NormalizerSettings(similarity=-0.1)

    # Invalid: above 1
    with pytest.raises(ValidationError, match="less than or equal to 1"):
        NormalizerSettings(similarity=1.1)


def test_normalizer_settings_validation_max_group_size_positive() -> None:
    """Test max_group_size must be >= 1."""
    NormalizerSettings(max_group_size=1)
    NormalizerSettings(max_group_size=10000)

    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        NormalizerSettings(max_group_size=0)

    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        NormalizerSettings(max_group_size=-1)


def test_normalizer_settings_env_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test NORMALIZER_ env prefix."""
    monkeypatch.setenv("NORMALIZER_SIMILARITY", "0.85")
    monkeypatch.setenv("NORMALIZER_MAX_GROUP_SIZE", "5000")
    monkeypatch.setenv("NORMALIZER_DRY_RUN", "false")

    settings = NormalizerSettings()
    assert settings.similarity == 0.85
    assert settings.max_group_size == 5000
    assert settings.dry_run is False


def test_get_normalizer_settings_cached() -> None:
    """Test get_normalizer_settings returns cached instance."""
    s1 = get_normalizer_settings()
    s2 = get_normalizer_settings()
    assert s1 is s2  # Same cached instance


def test_normalizer_settings_extra_ignored() -> None:
    """Test extra fields are ignored."""
    # Should not raise
    NormalizerSettings(unknown_field="value")
