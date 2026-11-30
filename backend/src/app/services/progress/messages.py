"""Localized human-readable progress messages."""

from src.app.contracts.progress.event_type import ProgressEventType

_MESSAGES: dict[str, dict[str, str]] = {
    "ru": {
        "main_pass": "Разбираю часть {part}",
        "resolving": "Собираю виджеты в части {part}",
        "found_directives": "Часть {part}: нашёл {widgets} виджетов, {quizzes} заданий",
        "assembling": "Готовлю часть {part}",
        "pipeline_main_pass": "Часть {part}: упрощаю текст",
        "pipeline_resolving": "Часть {part}: собираю виджеты",
        "pipeline_assembling": "Часть {part}: собираю страницу",
        "published": "Часть {part} готова",
        "part_ready": "Часть {part} готова",
        "queued": "Часть {part} ожидает обработки",
        "document_done": "Материал готов",
        "failed": "Обработка завершилась с ошибкой",  # noqa: RUF001
        "document_failed": "Не получилось подготовить материал",  # noqa: RUF001
        "error": "Произошла ошибка",
        "unknown": "Обновление состояния материала",
        # 2.7 Stage events
        "widget_ready": "Виджет «{widget_title}» готов",
        "widget_timeout": "Виджет не успел собраться",
        "widget_error": "Виджет не получился",
        "part_ready_msg": "Часть {part} готова",
        "part_failed_msg": "Часть {part} не получилась, генерация возвращена",
    },
    "en": {
        "main_pass": "Analyzing part {part}",
        "resolving": "Collecting widgets in part {part}",
        "found_directives": "Part {part}: Found {widgets} widgets, {quizzes} quizzes",
        "assembling": "Preparing part {part}",
        "pipeline_main_pass": "Part {part}: Simplifying text",
        "pipeline_resolving": "Part {part}: Collecting widgets",
        "pipeline_assembling": "Part {part}: Assembling page",
        "published": "Part {part} is ready",
        "part_ready": "Part {part} is ready",
        "queued": "Part {part} is queued",
        "document_done": "Your material is ready",
        "failed": "Processing finished with an error",
        "document_failed": "Could not prepare your material",
        "error": "An error occurred",
        "unknown": "Material status update",
        # 2.7 Stage events
        "widget_ready": "Widget «{widget_title}» is ready",
        "widget_timeout": "The widget did not finish in time",
        "widget_error": "The widget could not be built",
        "part_ready_msg": "Part {part} is ready",
        "part_failed_msg": "Part {part} failed, generation returned",
    },
}


def render_message(locale: str, event_type: ProgressEventType, stage: str | None, params: dict[str, object]) -> str:
    language = locale if locale in _MESSAGES else "en"
    key = (
        ("document_failed" if params.get("outcome") == "failed" or stage == "failed" else "document_done")
        if event_type is ProgressEventType.DOCUMENT_DONE
        else stage or event_type.value
    )
    template = _MESSAGES[language].get(key, _MESSAGES[language]["unknown"])
    try:
        return template.format(**params)
    except (KeyError, ValueError, IndexError):
        return _MESSAGES[language]["unknown"]


_PIPELINE_STAGE_KEYS = {
    "main_pass": "pipeline_main_pass",
    "resolving": "pipeline_resolving",
    "assembling": "pipeline_assembling",
}


def render_stage_message(locale: str, message_key: str, params: dict[str, object]) -> str:
    """Render a localized stage message for 2.7 pipeline events.

    Stage names shared with the legacy progress stream keep their 1.5
    messages in ``render_message`` and use the pipeline wording here.
    """
    language = locale if locale in _MESSAGES else "en"
    pipeline_key = _PIPELINE_STAGE_KEYS.get(message_key, message_key)
    template = _MESSAGES[language].get(pipeline_key, _MESSAGES[language]["unknown"])
    try:
        return template.format(**params)
    except (KeyError, ValueError, IndexError):
        return _MESSAGES[language]["unknown"]
