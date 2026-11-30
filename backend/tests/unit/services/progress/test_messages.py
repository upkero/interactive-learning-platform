"""Tests for progress messages."""

from src.app.contracts.progress import ProgressEventType
from src.app.services.progress.messages import render_message, render_stage_message


def test_render_message_uses_locale_and_stage() -> None:
    assert render_message("ru", ProgressEventType.PART_STATUS, "published", {"part": 2}) == "Часть 2 готова"
    assert render_message("en", ProgressEventType.PART_STATUS, "main_pass", {"part": 3}) == "Analyzing part 3"


def test_render_message_falls_back_to_english() -> None:
    assert render_message("de", ProgressEventType.DOCUMENT_DONE, None, {}) == "Your material is ready"


def test_render_message_uses_current_run_outcome_for_document_done() -> None:
    assert (
        render_message("en", ProgressEventType.DOCUMENT_DONE, "done", {"outcome": "failed"})
        == "Could not prepare your material"
    )


def test_render_stage_message_found_directives_ru() -> None:
    msg = render_stage_message("ru", "found_directives", {"part": "2", "widgets": 3, "quizzes": 4})
    assert "Часть 2" in msg
    assert "3 виджетов" in msg
    assert "4 заданий" in msg


def test_render_stage_message_found_directives_en() -> None:
    msg = render_stage_message("en", "found_directives", {"part": "1", "widgets": 2, "quizzes": 5})
    assert "Part 1" in msg
    assert "2 widgets" in msg
    assert "5 quizzes" in msg


def test_render_stage_message_widget_ready_ru() -> None:
    msg = render_stage_message("ru", "widget_ready", {"widget_title": "TCP Handshake"})
    assert "TCP Handshake" in msg
    assert "готов" in msg


def test_render_stage_message_widget_ready_en() -> None:
    msg = render_stage_message("en", "widget_ready", {"widget_title": "TCP Handshake"})
    assert "TCP Handshake" in msg
    assert "is ready" in msg


def test_render_stage_message_part_ready_ru() -> None:
    msg = render_stage_message("ru", "part_ready_msg", {"part": "3"})
    assert msg == "Часть 3 готова"


def test_render_stage_message_part_ready_en() -> None:
    msg = render_stage_message("en", "part_ready_msg", {"part": "2"})
    assert msg == "Part 2 is ready"


def test_render_stage_message_part_failed_ru() -> None:
    msg = render_stage_message("ru", "part_failed_msg", {"part": "4"})
    assert "Часть 4 не получилась" in msg
    assert "генерация возвращена" in msg


def test_render_stage_message_part_failed_en() -> None:
    msg = render_stage_message("en", "part_failed_msg", {"part": "5"})
    assert "Part 5 failed" in msg
    assert "generation returned" in msg


def test_render_stage_message_resolving_ru() -> None:
    msg = render_stage_message("ru", "resolving", {"part": "1"})
    assert "Часть 1" in msg
    assert "собираю виджеты" in msg


def test_render_stage_message_resolving_en() -> None:
    msg = render_stage_message("en", "resolving", {"part": "2"})
    assert "Part 2" in msg
    assert "Collecting widgets" in msg


def test_render_stage_message_assembling_ru() -> None:
    msg = render_stage_message("ru", "assembling", {"part": "3"})
    assert "Часть 3" in msg
    assert "собираю страницу" in msg


def test_render_stage_message_assembling_en() -> None:
    msg = render_stage_message("en", "assembling", {"part": "2"})
    assert "Part 2" in msg
    assert "Assembling page" in msg


def test_render_stage_message_main_pass_ru() -> None:
    msg = render_stage_message("ru", "main_pass", {"part": "2"})
    assert "Часть 2" in msg
    assert "упрощаю текст" in msg


def test_render_stage_message_main_pass_en() -> None:
    msg = render_stage_message("en", "main_pass", {"part": "3"})
    assert "Part 3" in msg
    assert "Simplifying text" in msg


def test_render_stage_message_fallback_to_unknown() -> None:
    msg = render_stage_message("ru", "nonexistent_key", {})
    assert msg == "Обновление состояния материала"

    msg = render_stage_message("en", "nonexistent_key", {})
    assert msg == "Material status update"


def test_render_stage_message_missing_params_fallback() -> None:
    # Missing required params should fall back to unknown
    msg = render_stage_message("ru", "found_directives", {})
    assert msg == "Обновление состояния материала"
