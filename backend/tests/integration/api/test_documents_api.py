"""Integration tests 1.4.3: upload and read of documents over the real API.

Runs against real Postgres and MinIO; the TaskDispatcher is replaced by
the recording fake (the broker is not part of this story). Acceptance:
a PDF upload creates the object in MinIO and the row in the DB, the
fake dispatcher receives ``enqueue_parse``, and a foreign document is
indistinguishable from a missing one (404).
"""

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.api.v1.middleware.rate_limit import limiter
from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents import (
    DocumentErrorCode,
    DocumentStatus,
    ImageDraft,
    MaterialRole,
    PartDraft,
    PartStatus,
    SourceType,
)
from src.app.contracts.quota import LedgerOp
from src.app.contracts.widgets import UsageStatus, WidgetFormat, WidgetKind, WidgetUsageDraft
from src.app.core.settings.ingest import IngestSettings
from src.app.exceptions.tasks import TaskDispatchError
from src.app.ingest.tokens import get_token_counter
from src.app.models.document import Document
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.quiz_attempt import QuizAttempt
from src.app.models.report import Report
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.repositories.generation_ledger_repository import GenerationLedgerRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.user_material_repository import UserMaterialRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.storage.object_keys import parsed_markdown_key
from src.main import create_app
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fakes.storage.object_storage_client import FakeObjectStorageClient

pytestmark = pytest.mark.integration

_PDF_PATH = Path(__file__).resolve().parents[2] / "support" / "fixtures" / "files" / "sample.pdf"
_PDF_BYTES = _PDF_PATH.read_bytes()
_DOCX_BYTES = (_PDF_PATH.parent / "sample.docx").read_bytes()
_MD_BYTES = b"# Notes\n\nSome markdown content for the title test.\n"
_PARSED_TOPIC_TEXTS = ("a" * 1200, "b" * 600)


@pytest.fixture
def dispatcher() -> FakeTaskDispatcher:
    return FakeTaskDispatcher()


@pytest.fixture
def client(dispatcher: FakeTaskDispatcher) -> Iterator[TestClient]:
    limiter.reset()
    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        app = cast(FastAPI, test_client.app)
        container = cast(ApplicationContainer, app.state.container)
        # the real dispatcher would need a broker; services take it from here
        container.__dict__["task_dispatcher"] = dispatcher
        yield test_client


def _register(client: TestClient, email: str | None = None) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email or f"user-{uuid4()}@example.com", "password": "long-enough-password"},
    )
    assert response.status_code == 201, response.text


def _upload(
    client: TestClient,
    *,
    filename: str = "lecture.pdf",
    title: str | None = None,
) -> Any:
    content_type = "application/pdf"
    if filename.endswith((".md", ".markdown")):
        content_type = "text/markdown"
    elif filename.endswith(".docx"):
        content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    content = _PDF_BYTES
    if filename.endswith((".md", ".markdown")):
        content = _MD_BYTES
    elif filename.endswith(".docx"):
        content = _DOCX_BYTES
    files = {"file": (filename, content, content_type)}
    data = {"title": title} if title is not None else None
    return client.post("/api/v1/documents", files=files, data=data)


async def test_upload_creates_minio_object_db_row_and_dispatches(
    client: TestClient, dispatcher: FakeTaskDispatcher, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    response = _upload(client)
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "uploaded"

    document_id = UUID(created["id"])

    # the fake dispatcher received the parse task after the commit
    assert dispatcher.calls == [("enqueue_parse", (document_id,))]

    # the DB row: uploaded, inspected content metadata
    async with session_factory() as session:
        record = await DocumentRepository(session).get(document_id)
    assert record is not None
    assert record.status.value == "uploaded"
    assert record.mime_type == "application/pdf"
    assert record.page_count is not None
    assert record.checksum
    assert record.object_key == f"{record.owner_id}/{document_id}/source.pdf"
    assert record.object_key.endswith(".pdf")

    # the object really is in the documents bucket
    container = cast(ApplicationContainer, cast(FastAPI, client.app).state.container)
    stored = await container.object_storage.get_object(bucket="documents", key=record.object_key)
    assert stored == _PDF_BYTES

    # reading it back: DocumentOut contract
    shown = client.get(f"/api/v1/documents/{document_id}")
    assert shown.status_code == 200
    body = shown.json()
    assert body["id"] == str(document_id)
    assert body["title"] == "lecture"
    assert body["status"] == "uploaded"
    assert body["role"] == "owner"
    assert body["parts"] == []
    assert body["shared_with"] == []
    # presigned source link to the stored object
    assert body["source_url"] is not None
    assert record.object_key in body["source_url"]


async def test_upload_titles_are_explicit_or_from_the_filename(client: TestClient) -> None:
    _register(client)
    titled = _upload(client, filename="notes.md", title="My Notes")
    assert titled.status_code == 201, titled.text
    shown = client.get(f"/api/v1/documents/{titled.json()['id']}")
    assert shown.status_code == 200
    assert shown.json()["title"] == "My Notes"

    default = _upload(client, filename="report-v2.docx")
    assert default.status_code == 201, default.text
    shown = client.get(f"/api/v1/documents/{default.json()['id']}")
    assert shown.status_code == 200
    assert shown.json()["title"] == "report-v2"


async def test_foreign_document_is_404(client: TestClient) -> None:
    _register(client, f"owner-{uuid4()}@example.com")
    created = _upload(client)
    assert created.status_code == 201

    # a different user: clear the cookie and register fresh
    client.cookies.clear()
    _register(client, f"stranger-{uuid4()}@example.com")

    shown = client.get(f"/api/v1/documents/{created.json()['id']}")
    assert shown.status_code == 404
    assert shown.json()["error_code"] == "document_not_found"


async def test_unknown_document_is_404(client: TestClient) -> None:
    _register(client)
    shown = client.get(f"/api/v1/documents/{uuid4()}")
    assert shown.status_code == 404
    assert shown.json()["error_code"] == "document_not_found"


@pytest.mark.parametrize(
    ("method", "path", "body", "error_code"),
    [
        ("GET", "/api/v1/documents/{id}", None, "document_not_found"),
        ("GET", "/api/v1/documents/{id}/topics", None, "document_not_found"),
        ("POST", "/api/v1/documents/{id}/plan", {"topic_ids": ["1"]}, "document_not_found"),
        (
            "POST",
            "/api/v1/documents/{id}/generate",
            {"topic_ids": ["1"], "answers": {"level": "novice", "goal": "exam", "depth": "standard"}},
            "document_not_found",
        ),
        ("GET", "/api/v1/parts/{id}", None, "part_not_found"),
        ("POST", "/api/v1/quiz-attempts", {"part_id": "{id}", "quiz_key": "q", "answer": "a"}, "quiz_not_found"),
        (
            "POST",
            "/api/v1/materials/share",
            {"document_id": "{id}", "email": "other@example.com"},
            "document_not_found",
        ),
        ("POST", "/api/v1/widgets/{id}/reports", {"reason": "wrong"}, "widget_not_found"),
    ],
)
async def test_missing_resources_return_domain_404(
    client: TestClient,
    session_factory: async_sessionmaker[AsyncSession],
    method: str,
    path: str,
    body: dict[str, object] | None,
    error_code: str,
) -> None:
    _register(client)
    missing = str(uuid4())
    request_body = {key: missing if value == "{id}" else value for key, value in body.items()} if body else None
    response = client.request(method, path.format(id=missing), json=request_body)
    assert response.status_code == 404, response.text
    assert response.json()["error_code"] == error_code


async def test_upload_without_a_cookie_is_401(client: TestClient) -> None:
    response = _upload(client)
    assert response.status_code == 401
    assert response.json()["error_code"] == "not_authenticated"


async def test_upload_rejects_unsupported_content(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    response = client.post("/api/v1/documents", files={"file": ("fake.pdf", b"not a pdf", "application/pdf")})
    assert response.status_code == 415
    assert response.json()["error_code"] == "unsupported_file_type"


async def test_import_creates_document_and_dispatches(client: TestClient, dispatcher: FakeTaskDispatcher) -> None:
    _register(client)
    response = client.post(
        "/api/v1/documents/import",
        json={"url": "https://docs.google.com/document/d/1AbC_dEf-123/edit"},
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "uploaded"
    document_id = UUID(created["id"])

    assert dispatcher.calls == [("enqueue_parse", (document_id,))]

    shown = client.get(f"/api/v1/documents/{document_id}")
    assert shown.status_code == 200
    body = shown.json()
    assert body["title"] == "Untitled"
    assert body["status"] == "uploaded"
    assert body["role"] == "owner"
    # for gdocs the source link is the original import link
    assert body["source_url"] == "https://docs.google.com/document/d/1AbC_dEf-123/edit"


@pytest.mark.parametrize("imported", [False, True])
async def test_queue_failure_releases_document_capacity(
    client: TestClient,
    dispatcher: FakeTaskDispatcher,
    session_factory: async_sessionmaker[AsyncSession],
    imported: bool,
) -> None:
    _register(client)
    dispatcher.fail_with = TaskDispatchError()
    if imported:
        response = client.post("/api/v1/documents/import", json={"url": "https://docs.google.com/document/d/abc/edit"})
    else:
        response = _upload(client)
    assert response.status_code == 503 and response.json()["error_code"] == "queue_unavailable"
    async with session_factory() as session:
        document = (await session.scalars(select(Document))).one()
        assert document.status == "failed" and document.error_code == "enqueue_failed"
    dispatcher.fail_with = None
    assert _upload(client).status_code == 201


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/document/d/1AbC/edit",
        "https://docs.google.com/spreadsheets/d/1AbC/edit",
        "https://docs.google.com/presentation/d/1AbC/edit",
        "https://docs.google.com/document/edit/1AbC",
        "not a link at all",
    ],
)
async def test_invalid_import_link_is_422(client: TestClient, dispatcher: FakeTaskDispatcher, url: str) -> None:
    _register(client)
    response = client.post("/api/v1/documents/import", json={"url": url})
    assert response.status_code == 422
    assert response.json()["error_code"] == "invalid_gdocs_url"
    assert dispatcher.calls == []


async def test_quiz_attempts_are_stored(client: TestClient, session_factory: async_sessionmaker[AsyncSession]) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    async with session_factory() as session, session.begin():
        parts = await DocumentPartRepository(session).list_by_document(document_id)
        part_id = parts[0].id
        await session.execute(
            update(DocumentPart)
            .where(DocumentPart.id == part_id)
            .values(
                status=PartStatus.PUBLISHED.value,
                content={
                    "quizzes": [{"key": "q", "type": "single_choice"}],
                    "answer_keys": {"q": {"correct_id": "a", "explanation": "yes"}},
                },
            )
        )
    for answer, expected in [("a", True), ("b", False)]:
        response = client.post(
            "/api/v1/quiz-attempts", json={"part_id": str(part_id), "quiz_key": "q", "answer": answer}
        )
        assert response.status_code == 200, response.text
        assert response.json()["is_correct"] is expected
    invalid = client.post("/api/v1/quiz-attempts", json={"part_id": str(part_id), "quiz_key": "q", "answer": ["a"]})
    assert invalid.status_code == 422 and invalid.json()["error_code"] == "invalid_quiz_answer"
    missing = client.post("/api/v1/quiz-attempts", json={"part_id": str(part_id), "quiz_key": "missing", "answer": "a"})
    assert missing.status_code == 404 and missing.json()["error_code"] == "quiz_not_found"
    async with session_factory() as session:
        assert (await session.scalars(select(func.count()).select_from(QuizAttempt))).one() == 2


async def test_published_part_accepts_section_without_topic(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    async with session_factory() as session, session.begin():
        part = (await DocumentPartRepository(session).list_by_document(document_id))[0]
        await session.execute(
            update(DocumentPart)
            .where(DocumentPart.id == part.id)
            .values(
                status=PartStatus.PUBLISHED.value,
                content={
                    "title": "Page",
                    "markdown": "# Unmatched",
                    "sections": [
                        {
                            "title": "Unmatched",
                            "anchor": "unmatched",
                            "topic_id": None,
                            "source_span": None,
                            "page": None,
                        }
                    ],
                },
            )
        )
    response = client.get(f"/api/v1/parts/{part.id}")
    assert response.status_code == 200, response.text
    section = response.json()["content"]["sections"][0]
    assert section["topic_id"] is None and section["source_span"] is None


async def test_published_part_returns_signed_widget_fallback_by_uuid(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    async with session_factory() as session, session.begin():
        part = (await DocumentPartRepository(session).list_by_document(document_id))[0]
        (image,) = await ImageRepository(session).add_many(
            document_id, [ImageDraft(object_key="figures/backup.png", width=100, height=100)]
        )
        await session.execute(
            update(DocumentPart)
            .where(DocumentPart.id == part.id)
            .values(
                status=PartStatus.PUBLISHED.value,
                content={
                    "title": "Widget fallback",
                    "markdown": '::widget{ref="wave"}',
                    "images": {"figure_alias": {"image_id": str(image.id)}},
                    "widgets": {
                        "wave": {
                            "status": "fallback",
                            "title": "Wave diagram",
                            "fallback": {"type": "image", "image_id": str(image.id)},
                        }
                    },
                },
            )
        )
    response = client.get(f"/api/v1/parts/{part.id}")
    assert response.status_code == 200, response.text
    content = response.json()["content"]
    fallback = content["widgets"]["wave"]["fallback"]
    assert fallback["image_id"] == str(image.id)
    assert fallback["url"] == content["images"]["figure_alias"]["url"]
    assert "figures/backup.png" in fallback["url"]


async def test_published_part_returns_params_for_each_config_widget_slot(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    library_params = {"values": [1, 2]}
    slot_params = {"values": [3, 4]}
    usage_params = {"values": [5, 6]}
    async with session_factory() as session, session.begin():
        part = (await DocumentPartRepository(session).list_by_document(document_id))[0]
        await PrimitiveRepository(session).upsert(
            primitive_id="chart", version="1.0.0", description="Chart", modes=["watch"], params_schema={}
        )
        widget = await WidgetRepository(session).create(
            kind=WidgetKind.CONFIG, primitive_id="chart", mode="watch", params=library_params
        )
        slot = {"status": "ready", "kind": "config", "title": "Chart", "widget_id": str(widget.id)}
        await session.execute(
            update(DocumentPart)
            .where(DocumentPart.id == part.id)
            .values(
                status=PartStatus.PUBLISHED.value,
                content={
                    "title": "Page",
                    "markdown": "# Charts",
                    "widgets": {
                        "adapted_usage": {**slot, "params": slot_params},
                        "empty_usage": {**slot, "params": slot_params},
                        "adapted_slot": {**slot, "params": slot_params},
                        "empty_slot": {**slot, "params": {}},
                        "library_fallback": slot,
                    },
                },
            )
        )
        await WidgetUsageRepository(session).add_many(
            part.id,
            [
                WidgetUsageDraft(
                    widget_id=widget.id, directive_ref=ref, position=position, params=params, status=UsageStatus.READY
                )
                for position, (ref, params) in enumerate((("adapted_usage", usage_params), ("empty_usage", {})))
            ],
        )
    response = client.get(f"/api/v1/parts/{part.id}")
    assert response.status_code == 200, response.text
    widgets = response.json()["content"]["widgets"]
    assert {ref: shown["params"] for ref, shown in widgets.items()} == {
        "adapted_usage": usage_params,
        "empty_usage": {},
        "adapted_slot": slot_params,
        "empty_slot": {},
        "library_fallback": library_params,
    }


async def test_published_part_returns_legacy_and_declarative_artifacts(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    container = cast(ApplicationContainer, cast(FastAPI, client.app).state.container)
    storage = FakeObjectStorageClient()
    container.__dict__["object_storage"] = storage
    document_id = await _new_parsed_document(client, session_factory)
    async with session_factory() as session, session.begin():
        part = (await DocumentPartRepository(session).list_by_document(document_id))[0]
        (image,) = await ImageRepository(session).add_many(
            document_id, [ImageDraft(object_key="figures/preview.png", width=100, height=100)]
        )
        program = {
            "version": 2,
            "variables": {"image_id": str(image.id)},
            "frames": [{"nodes": [{"kind": "heading", "text": "Test"}]}],
        }
        repo = WidgetRepository(session)
        legacy = await repo.create(kind=WidgetKind.CODE, source_tsx="old TSX", compiled_js="old ESM")
        declarative = await repo.create(
            kind=WidgetKind.CODE, format=WidgetFormat.GRASP_JSON, format_version=2, widget_program=program
        )
        slots: dict[str, object] = {
            ref: {"status": "ready", "kind": "code", "title": ref, "widget_id": str(widget.id)}
            for ref, widget in (("legacy", legacy), ("declarative", declarative))
        }
        slots["image_fallback"] = {
            "status": "fallback",
            "title": "Preview image",
            "fallback": {"type": "image", "image_id": str(image.id)},
        }
        await session.execute(
            update(DocumentPart)
            .where(DocumentPart.id == part.id)
            .values(
                status=PartStatus.PUBLISHED.value,
                content={"title": "Page", "markdown": "# Widgets", "widgets": slots},
            )
        )
    response = client.get(f"/api/v1/parts/{part.id}")
    assert response.status_code == 200, response.text
    widgets = response.json()["content"]["widgets"]
    assert widgets["legacy"]["compiled_js"] == "old ESM"
    assert widgets["legacy"]["mode"] == "steps"
    assert widgets["legacy"]["widget_program"] is None
    assert widgets["declarative"]["compiled_js"] is None
    assert widgets["declarative"]["format"] == "grasp-json"
    assert widgets["declarative"]["format_version"] == 2
    assert widgets["declarative"]["widget_program"] == program
    fallback = widgets["image_fallback"]["fallback"]
    assert fallback["image_id"] == str(image.id)
    assert fallback["url"].startswith("http://storage.local/images/figures/preview.png")
    assert storage.presign_get_url_calls == [("images", image.object_key, None)]


async def test_corrupt_answer_key_is_internal_error_with_context(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession], caplog: pytest.LogCaptureFixture
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    async with session_factory() as session, session.begin():
        part = (await DocumentPartRepository(session).list_by_document(document_id))[0]
        await session.execute(
            update(DocumentPart)
            .where(DocumentPart.id == part.id)
            .values(
                status=PartStatus.PUBLISHED.value,
                content={"quizzes": [{"key": "q", "type": "single_choice"}], "answer_keys": {"q": {"correct_id": 5}}},
            )
        )
    response = client.post("/api/v1/quiz-attempts", json={"part_id": str(part.id), "quiz_key": "q", "answer": "a"})
    assert response.status_code == 500
    assert response.json()["error_code"] == "internal_server_error"
    records = [record for record in caplog.records if record.message == "Published quiz answer key is invalid."]
    assert len(records) == 1
    assert records[0].levelname == "ERROR"
    assert vars(records[0])["part_id"] == str(part.id) and vars(records[0])["quiz_key"] == "q"


async def test_widget_reports_require_access_and_are_idempotent(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    async with session_factory() as session, session.begin():
        part = (await DocumentPartRepository(session).list_by_document(document_id))[0]
        widget = await WidgetRepository(session).create(kind=WidgetKind.CODE, source_tsx="x", compiled_js="x")
        await WidgetUsageRepository(session).add_many(
            part.id,
            [
                WidgetUsageDraft(
                    widget_id=widget.id, directive_ref="slot", position=0, params=None, status=UsageStatus.READY
                )
            ],
        )
    url = f"/api/v1/widgets/{widget.id}/reports"
    body = {"part_id": str(part.id), "reason": "ugly", "comment": "first"}
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json={**body, "comment": "duplicate"}).status_code == 200
    client.cookies.clear()
    _register(client)
    assert client.post(url, json=body).status_code == 404
    async with session_factory() as session:
        records = (await session.scalars(select(Report))).all()
    assert len(records) == 1 and records[0].comment == "first"


async def test_share_material_shows_for_recipient_without_spending_quota(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    email = f"recipient-{uuid4()}@example.com"
    _register(client, email)
    recipient_cookie = client.cookies.get("grasp_session")
    assert recipient_cookie is not None
    client.cookies.clear()
    document_id = await _new_parsed_document(client, session_factory)
    body = {"document_id": str(document_id), "email": email}
    owner_email = client.get("/api/v1/me").json()["email"]
    self_share = client.post("/api/v1/materials/share", json={**body, "email": owner_email})
    assert self_share.status_code == 422 and self_share.json()["error_code"] == "share_with_self"
    missing = client.post("/api/v1/materials/share", json={**body, "email": "missing@example.com"})
    assert missing.status_code == 422 and missing.json()["error_code"] == "recipient_not_registered"
    assert client.post("/api/v1/materials/share", json=body).status_code == 200
    assert client.post("/api/v1/materials/share", json=body).status_code == 200
    client.cookies.clear()
    client.cookies.set("grasp_session", recipient_cookie)
    listed = client.get("/api/v1/me/materials?filter=shared")
    assert listed.status_code == 200, listed.text
    assert [item["document_id"] for item in listed.json()] == [str(document_id)]
    assert client.post("/api/v1/materials/share", json=body).status_code == 404
    async with session_factory() as session:
        assert (await session.scalars(select(func.count()).select_from(GenerationLedger))).one() == 0


async def test_me_patch_and_quota(client: TestClient, session_factory: async_sessionmaker[AsyncSession]) -> None:
    _register(client)
    before = client.get("/api/v1/me")
    assert before.status_code == 200
    changed = client.patch("/api/v1/me", json={"notify_email": False})
    assert changed.status_code == 200
    assert changed.json() == {**before.json(), "notify_email": False}
    quota = client.get("/api/v1/me/quota")
    assert quota.status_code == 200
    assert quota.json()["monthly_limit"] == 20
    assert quota.json()["available"] == 20
    async with session_factory() as session, session.begin():
        await GenerationLedgerRepository(session).add(
            user_id=UUID(before.json()["id"]),
            op=LedgerOp.RESERVE,
            delta=-4,
            period_start=date.fromisoformat(quota.json()["period_start"]),
        )
    assert client.get("/api/v1/me/quota").json()["available"] == 16


async def test_materials_query_uses_one_statement(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    async with session_factory() as session:
        document = await DocumentRepository(session).get(document_id)
        assert document is not None
        queries: list[str] = []

        def count_sql(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: Any) -> None:
            queries.append(statement)

        engine = session.get_bind()
        event.listen(engine, "before_cursor_execute", count_sql)
        try:
            records = await UserMaterialRepository(session).list_details(document.owner_id, MaterialRole.OWNER)
        finally:
            event.remove(engine, "before_cursor_execute", count_sql)
        assert len(queries) == 1
        assert len(records) == 1 and records[0].parts_total == 3


async def test_import_counts_towards_the_processing_limit(client: TestClient) -> None:
    _register(client)
    first = client.post("/api/v1/documents/import", json={"url": "https://docs.google.com/document/d/first/edit"})
    second = _upload(client, filename="second.pdf")
    assert first.status_code == 201 and second.status_code == 201
    third = client.post("/api/v1/documents/import", json={"url": "https://docs.google.com/document/d/third/edit"})
    assert third.status_code == 429
    assert third.json()["error_code"] == "processing_limit_reached"


async def test_topics_tree_of_a_parsed_document(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    created = _upload(client, filename="lecture.pdf")
    document_id = UUID(created.json()["id"])

    # simulate the finished parse: parsed status, topic tree and parts
    async with session_factory() as session, session.begin():
        documents = DocumentRepository(session)
        document = await documents.get(document_id)
        assert document is not None
        await documents.set_status(document_id, DocumentStatus.PARSED)
        await documents.set_topic_tree(
            document_id,
            [
                {
                    "id": "topic-adaptive",
                    "title": "Adaptive learning",
                    "total_tokens": 320,
                    "children": [
                        {
                            "id": "topic-chunking",
                            "title": "Semantic chunking",
                            "level": 2,
                            "total_tokens": 178,
                            "children": [],
                        }
                    ],
                }
            ],
        )
        await DocumentPartRepository(session).add_many(
            document_id,
            [
                PartDraft(
                    index=0,
                    title="Part one",
                    topic_ids=["topic-adaptive", "topic-chunking"],
                    source_markdown="part one",
                    token_count=142,
                    quota_period_start=None,
                    profile={},
                ),
                PartDraft(
                    index=1,
                    title="Part two",
                    topic_ids=["topic-chunking"],
                    source_markdown="part two",
                    token_count=178,
                    quota_period_start=None,
                    profile={},
                ),
            ],
        )

    shown = client.get(f"/api/v1/documents/{document_id}/topics")
    assert shown.status_code == 200, shown.text
    topics = shown.json()["topics"]
    assert topics[0]["id"] == "topic-adaptive"
    assert topics[0]["level"] == 1
    assert topics[0]["tokens"] == 320  # 142 + 178, counted once in the subtree
    child = topics[0]["children"][0]
    assert child["id"] == "topic-chunking"
    assert child["level"] == 2
    assert child["tokens"] == 178


async def test_topics_of_a_parsing_document_is_409(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    created = _upload(client)
    document_id = UUID(created.json()["id"])
    async with session_factory() as session, session.begin():
        await DocumentRepository(session).set_status(document_id, DocumentStatus.PARSING)

    shown = client.get(f"/api/v1/documents/{document_id}/topics")
    assert shown.status_code == 409
    body = shown.json()
    assert body["error_code"] == "document_not_ready"
    assert body["status"] == "parsing"


async def test_topics_of_a_failed_document_carries_the_parse_error(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    created = _upload(client)
    document_id = UUID(created.json()["id"])
    async with session_factory() as session, session.begin():
        await DocumentRepository(session).set_status(
            document_id, DocumentStatus.FAILED, error_code=DocumentErrorCode.PARSE_FAILED
        )

    shown = client.get(f"/api/v1/documents/{document_id}/topics")
    assert shown.status_code == 409
    body = shown.json()
    assert body["error_code"] == "document_not_ready"
    # the client translates the code; the human text stays generic
    assert body["status"] == "failed"
    assert body["reason"] == "parse_failed"


async def test_failed_document_diagnostics_never_reach_api(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    created = _upload(client)
    document_id = UUID(created.json()["id"])
    secret = "worker exception: private details"
    async with session_factory() as session, session.begin():
        await DocumentRepository(session).set_status(
            document_id, DocumentStatus.FAILED, error_code=DocumentErrorCode.PARSE_FAILED, error_detail=secret
        )
    async with session_factory() as session:
        document = await DocumentRepository(session).get(document_id)
        assert document is not None and document.error_detail == secret
    detail = client.get(f"/api/v1/documents/{document_id}")
    assert detail.status_code == 200
    assert detail.json()["error_code"] == "parse_failed"
    assert "error_detail" not in detail.json() and secret not in detail.text
    for path, method, body in (
        ("topics", "GET", None),
        ("plan", "POST", {"topic_ids": ["1"]}),
    ):
        response = client.request(method, f"/api/v1/documents/{document_id}/{path}", json=body)
        assert response.status_code == 409
        assert response.json()["reason"] == "parse_failed"
        assert "error_detail" not in response.json() and secret not in response.text


async def test_failed_document_without_code_does_not_invent_reason(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    created = _upload(client)
    document_id = UUID(created.json()["id"])
    async with session_factory() as session, session.begin():
        await DocumentRepository(session).set_status(document_id, DocumentStatus.FAILED, error_detail="private")
    for path, method, body in (("topics", "GET", None), ("plan", "POST", {"topic_ids": ["1"]})):
        response = client.request(method, f"/api/v1/documents/{document_id}/{path}", json=body)
        assert response.status_code == 409
        assert response.json()["reason"] is None
        assert "private" not in response.text


async def test_topics_of_a_foreign_document_is_404(client: TestClient) -> None:
    _register(client, f"owner-{uuid4()}@example.com")
    created = _upload(client)
    client.cookies.clear()
    _register(client, f"stranger-{uuid4()}@example.com")

    shown = client.get(f"/api/v1/documents/{created.json()['id']}/topics")
    assert shown.status_code == 404
    assert shown.json()["error_code"] == "document_not_found"


async def test_plan_preview_is_stable_and_leaves_the_quota_journal_untouched(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    container = cast(ApplicationContainer, cast(FastAPI, client.app).state.container)
    container.__dict__["ingest_settings"] = IngestSettings(SPLIT_TARGET_TOKENS=250, SPLIT_MAX_TOKENS=500)
    _register(client)
    created = _upload(client, filename="lecture.pdf")
    document_id = UUID(created.json()["id"])
    await _make_parsed(document_id, session_factory, client)

    first = client.post(
        f"/api/v1/documents/{document_id}/plan",
        json={"topic_ids": ["topic-adaptive", "topic-quota"]},
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"/api/v1/documents/{document_id}/plan",
        json={"topic_ids": ["topic-adaptive", "topic-quota"]},
    )
    assert second.status_code == 200
    # two consecutive calls with the same topics give the same answer
    assert first.json() == second.json()

    body = first.json()
    assert body["cost"] == len(body["parts"]) == 2
    counter = get_token_counter()
    assert [part["tokens"] for part in body["parts"]] == [counter.count(text) for text in _PARSED_TOPIC_TEXTS]
    assert body["available"] == 20  # default monthly limit

    # the journal is untouched: nothing was reserved by the preview
    async with session_factory() as session:
        count = (await session.scalars(select(func.count()).select_from(GenerationLedger))).one()
    assert count == 0


async def _new_parsed_document(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession], *, monthly_limit: int = 20
) -> UUID:
    email = f"generation-{uuid4()}@example.com"
    _register(client, email)
    async with session_factory() as session, session.begin():
        user = await UserRepository(session).get_by_email(email)
        assert user is not None
        if monthly_limit != 20:
            from sqlalchemy import update

            from src.app.models.user import User

            await session.execute(update(User).where(User.id == user.id).values(monthly_limit=monthly_limit))
        document = await DocumentRepository(session).create(
            owner_id=user.id,
            title="Test",
            source_type=SourceType.UPLOAD,
            object_key="test.md",
            mime_type="text/markdown",
            size_bytes=1,
            checksum="d" * 64,
        )
        await UserMaterialRepository(session).create(user_id=user.id, document_id=document.id, role=MaterialRole.OWNER)
    await _make_parsed(document.id, session_factory, client)
    return document.id


async def test_generate_reserves_creates_parts_and_dispatches(
    client: TestClient, dispatcher: FakeTaskDispatcher, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    response = client.post(
        f"/api/v1/documents/{document_id}/generate",
        json={"topic_ids": ["topic-adaptive"], "answers": {"level": "novice", "goal": "exam", "depth": "standard"}},
    )
    assert response.status_code == 202, response.text
    result = response.json()
    assert result["cost"] == 1
    assert result["available"] == 19
    part_id = UUID(result["part_ids"][0])
    assert dispatcher.calls == [("enqueue_part", (part_id, True))]
    async with session_factory() as session:
        part = await DocumentPartRepository(session).get(part_id)
        document = await DocumentRepository(session).get(document_id)
        entries = (await session.scalars(select(GenerationLedger))).all()
    assert part is not None and part.index == 3 and part.source_markdown == "a" * 1200
    assert part.profile == {"level": "novice", "goal": "exam", "depth": "standard"}
    assert document is not None and document.status is DocumentStatus.GENERATING
    assert [(entry.op, entry.delta) for entry in entries] == [(LedgerOp.RESERVE.value, -1)]


async def test_latest_generation_counts_only_refunds_from_the_current_run(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    container = cast(ApplicationContainer, cast(FastAPI, client.app).state.container)
    container.__dict__["object_storage"] = FakeObjectStorageClient()
    document_id = await _new_parsed_document(client, session_factory)
    path = f"/api/v1/documents/{document_id}"
    assert client.get(path).json()["latest_generation"] is None

    async with session_factory() as session, session.begin():
        documents = DocumentRepository(session)
        parts = DocumentPartRepository(session)
        (current,) = await parts.add_many(
            document_id,
            [
                PartDraft(
                    index=3,
                    title="Current part",
                    topic_ids=["topic-adaptive"],
                    source_markdown="New content",
                    token_count=4,
                    quota_period_start=None,
                    profile={},
                ),
            ],
        )
        await documents.set_generation_start(document_id, current.index)
        await documents.set_status(document_id, DocumentStatus.GENERATING)
    active = client.get(path).json()
    assert active["latest_generation"] == {"start_index": 3, "outcome": "generating", "refunded_credits": 0}
    assert active["parts"][-1]["stage_changed_at"].endswith("Z")

    async with session_factory() as session, session.begin():
        documents = DocumentRepository(session)
        parts = DocumentPartRepository(session)
        journal = GenerationLedgerRepository(session)
        document = await documents.get(document_id)
        assert document is not None
        published, old_failed, *_ = await parts.list_by_document(document_id)
        for part_id, status in (
            (published.id, PartStatus.PUBLISHED),
            (old_failed.id, PartStatus.FAILED),
            (current.id, PartStatus.FAILED),
        ):
            await parts.transition(part_id, frozenset({PartStatus.QUEUED}), status)
        for part_id in (old_failed.id, current.id):
            await journal.add(
                user_id=document.owner_id,
                document_id=document_id,
                part_id=part_id,
                op=LedgerOp.REFUND,
                delta=1,
                period_start=date(2026, 12, 1),
            )
        await documents.refresh_status(document_id, generation_start_index=3)

    completed = client.get(path).json()
    assert completed["status"] == "done"
    assert completed["latest_generation"] == {"start_index": 3, "outcome": "failed", "refunded_credits": 1}


async def test_upload_parse_topics_plan_generate_without_existing_parts(
    client: TestClient, dispatcher: FakeTaskDispatcher, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    uploaded = _upload(client, filename="lecture.pdf")
    assert uploaded.status_code == 201
    document_id = UUID(uploaded.json()["id"])
    await _make_parsed(document_id, session_factory, client, seed_parts=False)
    topics = client.get(f"/api/v1/documents/{document_id}/topics")
    assert topics.status_code == 200 and topics.json()["topics"][0]["tokens"] == 320
    preview = client.post(f"/api/v1/documents/{document_id}/plan", json={"topic_ids": ["topic-adaptive"]})
    assert preview.status_code == 200 and preview.json()["cost"] == 1
    generated = client.post(
        f"/api/v1/documents/{document_id}/generate",
        json={"topic_ids": ["topic-adaptive"], "answers": {"level": "novice", "goal": "exam", "depth": "standard"}},
    )
    assert generated.status_code == 202, generated.text
    part_id = UUID(generated.json()["part_ids"][0])
    assert dispatcher.calls[-1] == ("enqueue_part", (part_id, True))
    async with session_factory() as session:
        part = await DocumentPartRepository(session).get(part_id)
    assert part is not None and part.index == 0 and part.source_markdown == "a" * 1200


async def test_generate_insufficient_quota_leaves_no_changes(
    client: TestClient, dispatcher: FakeTaskDispatcher, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory, monthly_limit=0)
    response = client.post(
        f"/api/v1/documents/{document_id}/generate",
        json={"topic_ids": ["topic-adaptive"], "answers": {"level": "novice", "goal": "exam", "depth": "standard"}},
    )
    assert response.status_code == 402, response.text
    assert response.json()["error_code"] == "quota_exceeded"
    assert response.json()["available"] == 0
    async with session_factory() as session:
        parts = await DocumentPartRepository(session).list_by_document(document_id)
        document = await DocumentRepository(session).get(document_id)
        entries = (await session.scalars(select(GenerationLedger))).all()
    assert len(parts) == 3
    assert document is not None and document.status is DocumentStatus.PARSED
    assert entries == []
    assert dispatcher.calls == []


async def test_generate_queue_failure_keeps_queued_part_and_reservation(
    client: TestClient, dispatcher: FakeTaskDispatcher, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    document_id = await _new_parsed_document(client, session_factory)
    dispatcher.fail_with = TaskDispatchError()
    response = client.post(
        f"/api/v1/documents/{document_id}/generate",
        json={"topic_ids": ["topic-adaptive"], "answers": {"level": "novice", "goal": "exam", "depth": "standard"}},
    )
    assert response.status_code == 503 and response.json()["error_code"] == "queue_unavailable"
    async with session_factory() as session:
        parts = await DocumentPartRepository(session).list_by_document(document_id)
        entries = (await session.scalars(select(GenerationLedger))).all()
    assert len(parts) == 4 and parts[-1].status.value == "queued"
    assert [(entry.op, entry.delta) for entry in entries] == [(LedgerOp.RESERVE.value, -1)]


async def test_plan_rejects_empty_and_unknown_selections(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    created = _upload(client)
    document_id = UUID(created.json()["id"])
    await _make_parsed(document_id, session_factory, client)

    empty = client.post(f"/api/v1/documents/{document_id}/plan", json={"topic_ids": []})
    assert empty.status_code == 422
    assert empty.json()["error_code"] == "empty_topic_selection"

    unknown = client.post(f"/api/v1/documents/{document_id}/plan", json={"topic_ids": ["nope"]})
    assert unknown.status_code == 422
    assert unknown.json()["error_code"] == "unknown_topic"
    answers = {"level": "novice", "goal": "exam", "depth": "standard"}
    for topic_ids, error_code in (([], "empty_topic_selection"), (["nope"], "unknown_topic")):
        response = client.post(
            f"/api/v1/documents/{document_id}/generate", json={"topic_ids": topic_ids, "answers": answers}
        )
        assert response.status_code == 422 and response.json()["error_code"] == error_code


async def test_plan_of_a_parsing_document_is_409(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    created = _upload(client)
    document_id = UUID(created.json()["id"])
    async with session_factory() as session, session.begin():
        await DocumentRepository(session).set_status(document_id, DocumentStatus.PARSING)

    response = client.post(f"/api/v1/documents/{document_id}/plan", json={"topic_ids": ["a"]})
    assert response.status_code == 409
    assert response.json()["error_code"] == "document_not_ready"
    assert response.json()["status"] == "parsing"


async def test_shared_user_cannot_plan_generate_or_read_parts(
    client: TestClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client, f"owner-{uuid4()}@example.com")
    created = _upload(client)
    document_id = UUID(created.json()["id"])
    await _make_parsed(document_id, session_factory, client)

    client.cookies.clear()
    _register(client, f"stranger-{uuid4()}@example.com")
    shared_user_id = UUID(client.get("/api/v1/me").json()["id"])
    async with session_factory() as session, session.begin():
        await UserMaterialRepository(session).create(
            user_id=shared_user_id, document_id=document_id, role=MaterialRole.SHARED
        )
    response = client.post(f"/api/v1/documents/{document_id}/plan", json={"topic_ids": ["topic-adaptive"]})
    assert response.status_code == 404
    assert response.json()["error_code"] == "document_not_found"
    generated = client.post(
        f"/api/v1/documents/{document_id}/generate",
        json={"topic_ids": ["topic-adaptive"], "answers": {"level": "novice", "goal": "exam", "depth": "standard"}},
    )
    assert generated.status_code == 404
    async with session_factory() as session:
        part = (await DocumentPartRepository(session).list_by_document(document_id))[0]
    assert client.get(f"/api/v1/parts/{part.id}").status_code == 200


async def _make_parsed(
    document_id: UUID, session_factory: async_sessionmaker[AsyncSession], client: TestClient, *, seed_parts: bool = True
) -> None:
    """Simulate a finished parse: parsed status, tree and parts (dev seed shape)."""
    async with session_factory() as session, session.begin():
        documents = DocumentRepository(session)
        document = await documents.get(document_id)
        assert document is not None
        await documents.set_status(document_id, DocumentStatus.PARSED)
        await documents.set_topic_tree(
            document_id,
            [
                {
                    "id": "topic-adaptive",
                    "title": "Adaptive learning",
                    "level": 1,
                    "start": 0,
                    "end": 1200,
                    "own_tokens": 142,
                    "total_tokens": 320,
                    "page": 1,
                    "image_ids": [],
                    "children": [
                        {
                            "id": "topic-chunking",
                            "title": "Semantic chunking",
                            "level": 2,
                            "start": 0,
                            "end": 600,
                            "own_tokens": 178,
                            "total_tokens": 178,
                            "page": 1,
                            "image_ids": [],
                            "children": [],
                        },
                        {
                            "id": "topic-tree",
                            "title": "Topic tree",
                            "level": 2,
                            "start": 600,
                            "end": 1200,
                            "own_tokens": 0,
                            "total_tokens": 0,
                            "page": 1,
                            "image_ids": [],
                            "children": [],
                        },
                    ],
                },
                {
                    "id": "topic-quota",
                    "title": "Quota and generation pipeline",
                    "level": 1,
                    "start": 1200,
                    "end": 1800,
                    "own_tokens": 96,
                    "total_tokens": 96,
                    "page": 2,
                    "image_ids": [],
                    "children": [],
                },
            ],
        )
        if seed_parts:
            await DocumentPartRepository(session).add_many(
                document_id,
                [
                    PartDraft(
                        index=0,
                        title="What adaptive learning is",
                        topic_ids=["topic-adaptive", "topic-chunking"],
                        source_markdown="part one",
                        token_count=142,
                        quota_period_start=None,
                        profile={},
                    ),
                    PartDraft(
                        index=1,
                        title="Topic tree and semantic chunks",
                        topic_ids=["topic-chunking", "topic-tree"],
                        source_markdown="part two",
                        token_count=178,
                        quota_period_start=None,
                        profile={},
                    ),
                    PartDraft(
                        index=2,
                        title="Quota and generation pipeline",
                        topic_ids=["topic-quota"],
                        source_markdown="part three",
                        token_count=96,
                        quota_period_start=None,
                        profile={},
                    ),
                ],
            )

    container = cast(ApplicationContainer, cast(FastAPI, client.app).state.container)
    await container.object_storage.put_object(
        bucket="documents",
        key=parsed_markdown_key(document.owner_id, document_id),
        data="".join(_PARSED_TOPIC_TEXTS).encode(),
        content_type="text/markdown",
    )


async def test_the_third_upload_in_processing_is_429(
    client: TestClient, dispatcher: FakeTaskDispatcher, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _register(client)
    first = _upload(client, filename="first.pdf")
    second = _upload(client, filename="second.pdf")
    assert first.status_code == 201 and second.status_code == 201
    assert dispatcher.calls == [
        ("enqueue_parse", (UUID(first.json()["id"]),)),
        ("enqueue_parse", (UUID(second.json()["id"]),)),
    ]

    third = _upload(client, filename="third.pdf")
    assert third.status_code == 429
    assert third.json()["error_code"] == "processing_limit_reached"

    # the first document still reads fine; the user has two in processing
    first_document_id = UUID(first.json()["id"])
    shown = client.get(f"/api/v1/documents/{first_document_id}")
    assert shown.status_code == 200
    async with session_factory() as session:
        record = await DocumentRepository(session).get(first_document_id)
    assert record is not None
    async with session_factory() as session:
        assert await DocumentRepository(session).count_active(record.owner_id) == 2
