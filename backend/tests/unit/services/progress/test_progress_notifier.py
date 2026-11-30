"""Unit tests for the stage events of the PipelineProgressNotifier."""

from uuid import uuid4

import pytest

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.progress import ProgressEventType
from src.app.services.progress.progress_notifier import PipelineProgressNotifier
from tests.support.fakes.services.progress_notifier import RecordingPipelineNotifier

pytestmark = pytest.mark.unit


class TestStage:
    """Tests for the stage() method."""

    @pytest.mark.asyncio
    async def test_stage_main_pass_emits_part_status_event(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="ru",
            part_name="2",
            stage=PartStatus.MAIN_PASS,
            message_key="main_pass",
        )

        assert len(base.events) == 1
        event_type, stage, message, key_terms = base.events[0]
        assert event_type == ProgressEventType.PART_STATUS
        assert stage == "main_pass"
        assert "Часть 2" in message
        assert "упрощаю текст" in message
        assert key_terms is None

    @pytest.mark.asyncio
    async def test_stage_assembling_emits_part_status_event(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="3",
            stage=PartStatus.ASSEMBLING,
            message_key="assembling",
        )

        assert len(base.events) == 1
        event_type, stage, message, key_terms = base.events[0]
        assert event_type == ProgressEventType.PART_STATUS
        assert stage == "assembling"
        assert "Part 3" in message
        assert "Assembling page" in message
        assert key_terms is None

    @pytest.mark.asyncio
    async def test_stage_resolving_emits_stage_event(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            stage=PartStatus.RESOLVING,
            message_key="found_directives",
            widgets=3,
            quizzes=4,
        )

        assert len(base.events) == 1
        event_type, stage, message, key_terms = base.events[0]
        assert event_type == ProgressEventType.STAGE
        assert stage == "resolving"
        assert "Part 1" in message
        assert "Found 3 widgets" in message
        assert "4 quizzes" in message
        assert key_terms is None

    @pytest.mark.asyncio
    async def test_stage_uses_english_for_unknown_locale(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="de",
            part_name="3",
            stage=PartStatus.RESOLVING,
            message_key="resolving",
        )

        assert len(base.events) == 1
        _, _, message, _ = base.events[0]
        # Unknown locale falls back to "en", which uses the "resolving" template
        assert "Part 3" in message
        assert "Collecting widgets" in message

    @pytest.mark.asyncio
    async def test_stage_allows_explicit_event_type_override(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            stage=PartStatus.MAIN_PASS,
            message_key="main_pass",
            event_type=ProgressEventType.STAGE,  # Override default PART_STATUS
        )

        assert len(base.events) == 1
        event_type, stage, _message, _ = base.events[0]
        assert event_type == ProgressEventType.STAGE
        assert stage == "main_pass"


class TestPartReady:
    """Tests for the part_ready() method."""

    @pytest.mark.asyncio
    async def test_part_ready_emits_part_ready_type_event(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.part_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="2",
            key_terms=("TCP", "SYN", "ACK"),
        )

        assert len(base.events) == 1
        event_type, stage, message, key_terms = base.events[0]
        assert event_type == ProgressEventType.PART_READY
        assert stage == "published"
        assert "Part 2 is ready" in message
        assert key_terms == ("TCP", "SYN", "ACK")

    @pytest.mark.asyncio
    async def test_part_ready_russian_message(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.part_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="ru",
            part_name="3",
            key_terms=("term1", "term2"),
        )

        assert len(base.events) == 1
        event_type, stage, message, key_terms = base.events[0]
        assert event_type == ProgressEventType.PART_READY
        assert stage == "published"
        assert "Часть 3 готова" in message
        assert key_terms == ("term1", "term2")

    @pytest.mark.asyncio
    async def test_part_ready_empty_key_terms(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.part_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            key_terms=(),
        )

        assert len(base.events) == 1
        _, _, _, key_terms = base.events[0]
        assert key_terms == ()


class TestPartFailed:
    """Tests for the part_failed() method."""

    @pytest.mark.asyncio
    async def test_part_failed_emits_error_event(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.part_failed(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="5",
            reason="TimeoutError",
        )

        assert len(base.events) == 1
        event_type, stage, message, key_terms = base.events[0]
        assert event_type == ProgressEventType.ERROR
        assert stage == "failed"
        assert "Part 5 failed" in message
        assert "generation returned" in message
        # Technical reason should not be in user message
        assert "TimeoutError" not in message
        assert key_terms is None

    @pytest.mark.asyncio
    async def test_part_failed_russian_message(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.part_failed(
            document_id=doc_id,
            part_id=part_id,
            locale="ru",
            part_name="4",
            reason="SomeException",
        )

        assert len(base.events) == 1
        _, stage, message, _ = base.events[0]
        assert stage == "failed"
        assert "Часть 4 не получилась" in message
        assert "SomeException" not in message


class TestEventOrder:
    """Tests for correct event ordering."""

    @pytest.mark.asyncio
    async def test_events_fire_in_correct_order_main_pass_resolving_assembling_published(self) -> None:
        """Verify that stage events fire in correct order: main_pass -> resolving -> assembling -> published."""
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base, throttle_seconds=0.01)

        doc_id = uuid4()
        part_id = uuid4()

        # Simulate pipeline progression
        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            stage=PartStatus.MAIN_PASS,
            message_key="main_pass",
        )

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            stage=PartStatus.RESOLVING,
            message_key="found_directives",
            widgets=3,
            quizzes=2,
        )

        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w1",
            title="Test Widget",
            status="ready",
        )

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            stage=PartStatus.ASSEMBLING,
            message_key="assembling",
        )

        await notifier.part_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            key_terms=("term1",),
        )

        # Verify order
        assert len(base.events) == 5
        assert base.events[0][0] == ProgressEventType.PART_STATUS
        assert base.events[0][1] == "main_pass"

        assert base.events[1][0] == ProgressEventType.STAGE
        assert base.events[1][1] == "resolving"

        assert base.events[2][0] == ProgressEventType.STAGE
        assert base.events[2][1] == "resolving"  # widget_ready with status=ready

        assert base.events[3][0] == ProgressEventType.PART_STATUS
        assert base.events[3][1] == "assembling"

        assert base.events[4][0] == ProgressEventType.PART_READY
        assert base.events[4][1] == "published"
        assert base.events[4][3] == ("term1",)

    @pytest.mark.asyncio
    async def test_widget_ready_fires_before_part_ready(self) -> None:
        """Widget ready events should be emitted during resolving, before part_ready."""
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base, throttle_seconds=0.01)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.stage(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            stage=PartStatus.RESOLVING,
            message_key="resolving",
        )

        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w1",
            title="Test Widget",
            status="ready",
        )

        await notifier.part_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            key_terms=("term1",),
        )

        # Widget ready at index 1, part_ready at index 2
        assert len(base.events) == 3
        assert base.events[1][0] == ProgressEventType.STAGE  # widget_ready
        assert base.events[1][1] == "resolving"
        assert base.events[2][0] == ProgressEventType.PART_READY
        assert base.events[2][1] == "published"
