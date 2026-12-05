"""Localized human-readable progress messages."""

from src.app.contracts.documents.readable_document import RunOutcome
from src.app.contracts.documents.statuses import DocumentStatus
from src.app.contracts.progress.event import MessageParams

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
        "parsing": "Разбираю документ",
        "images_extracted": "Изображения извлечены",
        "parsing_failed": "Не удалось разобрать документ",  # noqa: RUF001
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
        "parsing": "Parsing document",
        "images_extracted": "Images extracted",
        "parsing_failed": "Document parsing failed",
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


def render_message(locale: str, message_key: str, params: MessageParams) -> str:
    if not message_key:
        return ""
    language = locale if locale in _MESSAGES else "en"
    template = _MESSAGES[language].get(message_key, _MESSAGES[language]["unknown"])
    try:
        return template.format(**params)
    except (KeyError, ValueError, IndexError):
        return _MESSAGES[language]["unknown"]


_PIPELINE_STAGE_KEYS = {
    "main_pass": "pipeline_main_pass",
    "resolving": "pipeline_resolving",
    "assembling": "pipeline_assembling",
}


def pipeline_message_key(message_key: str) -> str:
    """Choose pipeline wording where a stage has multiple templates."""
    return _PIPELINE_STAGE_KEYS.get(message_key, message_key)


def render_stage_message(locale: str, message_key: str, params: MessageParams) -> str:
    return render_message(locale, pipeline_message_key(message_key), params)


def document_done_message_key(status: DocumentStatus, outcome: RunOutcome) -> str:
    return "document_failed" if outcome == "failed" or status is DocumentStatus.FAILED else "document_done"
