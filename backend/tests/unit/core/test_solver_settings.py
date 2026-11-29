"""Unit tests of solver settings (story 2.3)."""

import pytest
from pydantic import ValidationError

from src.app.core.settings.solver import SolverSettings


def _settings(**overrides: object) -> SolverSettings:
    values: dict[str, object] = {
        "search_overfetch": 40,
        "search_max_distance": 0.4449,
    }
    values.update(overrides)
    return SolverSettings(_env_file=None, **values)  # type: ignore[arg-type]


def test_search_overfetch_default_is_valid() -> None:
    settings = _settings()
    assert settings.search_overfetch == 40


@pytest.mark.parametrize(
    ("value", "should_pass"),
    [
        (1, True),
        (40, True),
        (100, True),
        (500, True),
        (1000, True),
        (0, False),
        (-1, False),
        (1001, False),
        (2000, False),
    ],
)
def test_search_overfetch_bounds(value: int, should_pass: bool) -> None:
    if should_pass:
        settings = _settings(search_overfetch=value)
        assert settings.search_overfetch == value
    else:
        with pytest.raises(ValidationError):
            _settings(search_overfetch=value)


def test_search_overfetch_env_var_is_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOLVER_SEARCH_OVERFETCH", "1001")
    with pytest.raises(ValidationError):
        SolverSettings(_env_file=None)


def test_search_overfetch_env_var_valid_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOLVER_SEARCH_OVERFETCH", "500")
    settings = SolverSettings(_env_file=None)
    assert settings.search_overfetch == 500
