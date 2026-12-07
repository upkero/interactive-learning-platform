"""Read accessible published parts without disclosing quiz solutions."""

from collections.abc import Callable, Iterator
from copy import deepcopy
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.part_details import PartDetails
from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.widgets import WidgetKind
from src.app.exceptions.documents import PartNotFoundError
from src.app.interfaces.repositories.documents import (
    DocumentPartRepositoryProtocol,
    ImageRepositoryProtocol,
    UserMaterialRepositoryProtocol,
)
from src.app.interfaces.repositories.widgets import WidgetRepositoryProtocol, WidgetUsageRepositoryProtocol
from src.app.interfaces.storage.object_storage_client import ObjectStorageClient
from src.app.services.documents.image_url_resolver import ImageUrlResolver

_PUBLIC_CONTENT_FIELDS = frozenset(
    {"schema_version", "title", "markdown", "key_terms", "widgets", "images", "quizzes", "sources", "sections"}
)


def _public_quiz(quiz: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {key: quiz[key] for key in ("key", "ref", "type", "prompt", "unit") if key in quiz}
    for field in ("options", "items"):
        if field in quiz:
            options = quiz[field]
            if not isinstance(options, list) or any(not isinstance(option, dict) for option in options):
                raise ValueError("Invalid quiz options in published content")
            result[field] = [{key: option[key] for key in ("id", "text") if key in option} for option in options]
    return result


def _image_references(content: dict[str, object]) -> Iterator[dict[str, object]]:
    """Yield the image references declared by the published content schema."""
    images = content.get("images")
    if isinstance(images, dict):
        for image in images.values():
            if isinstance(image, dict):
                yield image

    widgets = content.get("widgets")
    if isinstance(widgets, dict):
        for widget in widgets.values():
            if not isinstance(widget, dict) or widget.get("status") not in ("pending", "fallback"):
                continue
            fallback = widget.get("fallback")
            if isinstance(fallback, dict) and fallback.get("type") == "image":
                yield fallback


class PartQueryService:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        parts: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        materials: Callable[[AsyncSession], UserMaterialRepositoryProtocol],
        images: Callable[[AsyncSession], ImageRepositoryProtocol],
        widgets: Callable[[AsyncSession], WidgetRepositoryProtocol],
        usages: Callable[[AsyncSession], WidgetUsageRepositoryProtocol],
        storage: ObjectStorageClient,
    ) -> None:
        self._session_factory = session_factory
        self._parts = parts
        self._materials = materials
        self._images = images
        self._widgets = widgets
        self._usages = usages
        self._storage = storage

    async def get(self, *, user_id: UUID, part_id: UUID) -> PartDetails:
        async with self._session_factory() as session:
            part = await self._parts(session).get(part_id)
            if part is None or await self._materials(session).get_role(user_id, part.document_id) is None:
                raise PartNotFoundError()
            if part.status is not PartStatus.PUBLISHED or part.content is None:
                return PartDetails(part=part, content=None)

            content: dict[str, object] = deepcopy(
                {key: value for key, value in part.content.items() if key in _PUBLIC_CONTENT_FIELDS}
            )
            quizzes = content.get("quizzes", [])
            if not isinstance(quizzes, list) or any(not isinstance(quiz, dict) for quiz in quizzes):
                raise ValueError("Invalid quizzes in published content")
            content["quizzes"] = [_public_quiz(quiz) for quiz in quizzes]
            await self._fill_widgets(content, part_id, self._widgets(session), self._usages(session))
            await self._fill_images(content, part.document_id, self._images(session))
            return PartDetails(part=part, content=content)

    async def _fill_widgets(
        self,
        content: dict[str, object],
        part_id: UUID,
        widgets: WidgetRepositoryProtocol,
        usages: WidgetUsageRepositoryProtocol,
    ) -> None:
        slots = content.get("widgets", {})
        if not isinstance(slots, dict):
            raise ValueError("Invalid widget slots in published content")
        if any(not isinstance(slot, dict) for slot in slots.values()):
            raise ValueError("Invalid widget slot in published content")
        directives = {
            ref: (directive, UUID(str(directive["widget_id"])))
            for ref, directive in slots.items()
            if directive.get("status") == "ready" and directive.get("widget_id") is not None
        }
        if not directives:
            return
        widget_ids = [widget_id for _, widget_id in directives.values()]
        records = {record.id: record for record in await widgets.get_many(widget_ids)}
        if not records:
            return
        usage_params = {
            (usage.directive_ref, usage.widget_id): usage.params for usage in await usages.list_ready_for_part(part_id)
        }

        for ref, (directive, widget_id) in directives.items():
            widget = records.get(widget_id)
            if widget is None:
                continue
            params = usage_params.get((ref, widget_id))
            if params is None:
                params = directive.get("params")
            if params is None:
                params = widget.params
            if widget.kind is WidgetKind.CODE:
                directive.pop("primitive_id", None)
                directive["kind"] = "code"
                mode = widget.mode or directive.get("mode")
                directive.update(
                    compiled_js=widget.compiled_js,
                    format=widget.format,
                    format_version=widget.format_version,
                    widget_program=widget.widget_program,
                    mode=mode if mode in ("watch", "steps", "predict") else "steps",
                    params=params if params is not None else {},
                    labels=widget.labels if widget.labels is not None else directive.get("labels", {}),
                )
            else:
                directive.pop("compiled_js", None)
                directive.pop("labels", None)
                directive["kind"] = "config"
                directive.update(primitive_id=widget.primitive_id, mode=widget.mode, params=params)

    async def _fill_images(
        self,
        content: dict[str, object],
        document_id: UUID,
        images: ImageRepositoryProtocol,
    ) -> None:
        references: dict[UUID, list[dict[str, object]]] = {}
        for reference in _image_references(content):
            reference.pop("url", None)
            try:
                image_id = UUID(str(reference.get("image_id")))
            except ValueError:
                continue
            references.setdefault(image_id, []).append(reference)

        if not references:
            return

        resolver = ImageUrlResolver(image_repository=images, object_storage=self._storage)
        urls = await resolver.resolve(list(references), document_id=document_id)
        for image_id, url in urls.items():
            for reference in references[image_id]:
                reference["url"] = url


__all__ = ["PartQueryService"]
