"""Unit tests for the widget events of the PipelineProgressNotifier."""

import asyncio
from uuid import uuid4

import pytest

from src.app.contracts.progress import ProgressEventType
from src.app.services.progress.progress_notifier import (
    _WIDGET_THROTTLE_SECONDS,
    PipelineProgressNotifier,
)
from tests.support.fakes.services.progress_notifier import RecordingPipelineNotifier

pytestmark = pytest.mark.unit


class TestWidgetReady:
    """Tests for the widget_ready() method with throttling."""

    @pytest.mark.asyncio
    async def test_widget_ready_emits_stage_event_with_resolving_stage_for_ready(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base, throttle_seconds=0.1)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w1",
            title="TCP Handshake",
            status="ready",
        )

        assert len(base.events) == 1
        event_type, stage, message, key_terms = base.events[0]
        assert event_type == ProgressEventType.STAGE
        assert stage == "resolving"
        assert "TCP Handshake" in message
        assert "is ready" in message
        assert key_terms is None

    @pytest.mark.asyncio
    async def test_widget_ready_emits_error_event_for_failed_status(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base, throttle_seconds=0.1)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w2",
            title="Connection State",
            status="fallback",
        )

        assert len(base.events) == 1
        event_type, stage, _message, key_terms = base.events[0]
        assert event_type == ProgressEventType.ERROR
        assert stage == "failed"
        assert key_terms is None

    @pytest.mark.asyncio
    async def test_widget_ready_russian_message(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base, throttle_seconds=0.1)

        doc_id = uuid4()
        part_id = uuid4()

        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="ru",
            part_name="1",
            widget_ref="w1",
            title="TCP Handshake",
            status="ready",
        )

        assert len(base.events) == 1
        _, _, message, _ = base.events[0]
        assert "TCP Handshake" in message
        assert "готов" in message

    @pytest.mark.asyncio
    async def test_widget_ready_throttles_within_period(self) -> None:
        base = RecordingPipelineNotifier()
        throttle = 2.0
        notifier = PipelineProgressNotifier(base, throttle_seconds=throttle)

        doc_id = uuid4()
        part_id = uuid4()

        # First event should pass
        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w1",
            title="Widget 1",
            status="ready",
        )

        # Immediate second event for same widget should be throttled
        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w1",
            title="Widget 1",
            status="ready",
        )

        # Third event for different widget should also be throttled (within period)
        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w2",
            title="Widget 2",
            status="ready",
        )

        assert len(base.events) == 1  # Only first event emitted

    @pytest.mark.asyncio
    async def test_widget_ready_allows_after_throttle_period(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base, throttle_seconds=0.2)

        doc_id = uuid4()
        part_id = uuid4()

        # First event
        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w1",
            title="Widget 1",
            status="ready",
        )

        # Wait for throttle period
        await asyncio.sleep(0.25)

        # Second event should pass after throttle period
        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id,
            locale="en",
            part_name="1",
            widget_ref="w2",
            title="Widget 2",
            status="ready",
        )

        assert len(base.events) == 2

    @pytest.mark.asyncio
    async def test_widget_ready_different_parts_have_separate_throttles(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base, throttle_seconds=0.2)

        doc_id = uuid4()
        part_id_1 = uuid4()
        part_id_2 = uuid4()

        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id_1,
            locale="en",
            part_name="1",
            widget_ref="w1",
            title="Widget Part 1",
            status="ready",
        )

        await notifier.widget_ready(
            document_id=doc_id,
            part_id=part_id_2,
            locale="en",
            part_name="2",
            widget_ref="w1",
            title="Widget Part 2",
            status="ready",
        )

        # Both should emit - different parts
        assert len(base.events) == 2


class TestThrottleConfiguration:
    """Tests for throttle configuration."""

    @pytest.mark.asyncio
    async def test_default_throttle_is_2_seconds(self) -> None:
        base = RecordingPipelineNotifier()
        notifier = PipelineProgressNotifier(base)

        # Check internal throttle value
        assert notifier._throttle == _WIDGET_THROTTLE_SECONDS
        assert _WIDGET_THROTTLE_SECONDS == 2.0

    @pytest.mark.asyncio
    async def test_custom_throttle_value(self) -> None:
        base = RecordingPipelineNotifier()
        custom_throttle = 0.5
        notifier = PipelineProgressNotifier(base, throttle_seconds=custom_throttle)

        assert notifier._throttle == custom_throttle
