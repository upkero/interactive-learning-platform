"""Unit tests for sandbox contracts and FakeSandbox implementation.

Tests:
- SandboxRunRequest construction and validation
- SandboxRunResult construction and defaults
- FakeSandbox request recording
- FakeSandbox sequential responses
- FakeSandbox scripted exception
- FakeSandbox empty queue assertion
"""

import pytest

from src.app.contracts.sandbox.run import SandboxRunRequest, SandboxRunResult
from src.app.exceptions.sandbox import (
    SandboxError,
    SandboxTimeoutError,
    SandboxUnavailableError,
)
from src.app.interfaces.sandbox import Sandbox
from tests.support.fakes.sandbox import FakeSandbox

pytestmark = pytest.mark.unit


class TestSandboxRunRequest:
    """Tests for SandboxRunRequest frozen dataclass."""

    def test_minimal_request_with_required_fields_only(self) -> None:
        """Minimal request requires only source_tsx."""
        request = SandboxRunRequest(source_tsx="const x = 1;")
        assert request.source_tsx == "const x = 1;"
        assert request.param_sets == ({},)
        assert request.mode == "predict"
        assert request.labels == {}
        assert request.locale == "en"
        assert request.viewport_width == 800
        assert request.viewport_height == 500

    def test_full_request_with_all_fields(self) -> None:
        """Full request can specify all fields."""
        request = SandboxRunRequest(
            source_tsx="export default function Widget() { return <div/>; }",
            param_sets=({"size": "large"}, {"size": "small"}),
            mode="watch",
            labels={"primitive_id": "widget-123", "test_case": "layout"},
            locale="ru",
            viewport_width=1024,
            viewport_height=768,
        )
        assert request.source_tsx == "export default function Widget() { return <div/>; }"
        assert len(request.param_sets) == 2
        assert request.param_sets[0]["size"] == "large"
        assert request.param_sets[1]["size"] == "small"
        assert request.mode == "watch"
        assert request.labels["primitive_id"] == "widget-123"
        assert request.locale == "ru"
        assert request.viewport_width == 1024
        assert request.viewport_height == 768

    def test_param_sets_converts_list_to_tuple(self) -> None:
        """Param sets can be provided as list and get frozen."""
        request = SandboxRunRequest(
            source_tsx="code",
            param_sets=[{"a": 1}, {"b": 2}],  # type: ignore[arg-type]
        )
        assert isinstance(request.param_sets, tuple)
        assert len(request.param_sets) == 2

    def test_request_is_frozen(self) -> None:
        """SandboxRunRequest is immutable (frozen)."""
        request = SandboxRunRequest(source_tsx="code")
        with pytest.raises(AttributeError):
            request.source_tsx = "other code"  # type: ignore[misc]

    def test_mode_validation_literal_types(self) -> None:
        """Mode must be one of the Literal values."""
        assert SandboxRunRequest(source_tsx="code", mode="watch").mode == "watch"
        assert SandboxRunRequest(source_tsx="code", mode="steps").mode == "steps"
        assert SandboxRunRequest(source_tsx="code", mode="predict").mode == "predict"

    def test_rejects_more_than_three_param_sets(self) -> None:
        """The sandbox renders at most three parameter sets."""
        with pytest.raises(ValueError, match="at most 3"):
            SandboxRunRequest(
                source_tsx="code",
                param_sets=({"a": 1}, {"b": 2}, {"c": 3}, {"d": 4}),
            )

    def test_empty_param_sets_use_one_empty_set(self) -> None:
        assert SandboxRunRequest(source_tsx="code", param_sets=()).param_sets == ({},)

    @pytest.mark.parametrize(("width", "height"), [(1, 1), (1920, 1080)])
    def test_accepts_viewport_boundaries(self, width: int, height: int) -> None:
        request = SandboxRunRequest(source_tsx="code", viewport_width=width, viewport_height=height)
        assert (request.viewport_width, request.viewport_height) == (width, height)

    @pytest.mark.parametrize(("width", "height"), [(0, 1), (1, 0), (1921, 1080), (1920, 1081), (True, 1)])
    def test_rejects_invalid_viewport(self, width: int, height: int) -> None:
        with pytest.raises(ValueError, match="viewport_"):
            SandboxRunRequest(source_tsx="code", viewport_width=width, viewport_height=height)


class TestSandboxRunResult:
    """Tests for SandboxRunResult frozen dataclass."""

    def test_ok_result_with_minimal_fields(self) -> None:
        """Minimal success result requires only ok=True."""
        result = SandboxRunResult(ok=True)
        assert result.ok is True
        assert result.compiled_js is None
        assert result.console_errors == ()
        assert result.screenshots_png_base64 == ()
        assert result.timings == {}

    def test_error_result(self) -> None:
        """Error result with ok=False."""
        result = SandboxRunResult(
            ok=False,
            console_errors=("Syntax error on line 10", "TypeScript error"),
        )
        assert result.ok is False
        assert result.compiled_js is None
        assert len(result.console_errors) == 2
        assert "TypeScript error" in result.console_errors

    def test_success_result_with_compiled_js(self) -> None:
        """Success result includes compiled ES module."""
        js_code = "export default function Widget() { return React.createElement('div'); }"
        result = SandboxRunResult(
            ok=True,
            compiled_js=js_code,
        )
        assert result.ok is True
        assert result.compiled_js == js_code

    def test_result_with_screenshots(self) -> None:
        """Result includes base64-encoded PNG screenshots."""
        screenshot1 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        screenshot2 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
        result = SandboxRunResult(
            ok=True,
            compiled_js="js code",
            screenshots_png_base64=(screenshot1, screenshot2),
        )
        assert len(result.screenshots_png_base64) == 2
        assert result.screenshots_png_base64[0] == screenshot1

    def test_result_with_timings(self) -> None:
        """Result includes the timings reported by the sandbox."""
        timings = {"total_ms": 123.45, "render_ms": 98.76}
        result = SandboxRunResult(ok=True, timings=timings)
        assert result.timings == timings
        assert result.timings["total_ms"] == 123.45

    def test_result_is_frozen(self) -> None:
        """SandboxRunResult is immutable (frozen)."""
        result = SandboxRunResult(ok=True)
        with pytest.raises(AttributeError):
            result.ok = False  # type: ignore[misc]

    def test_result_converts_list_to_tuple_for_errors(self) -> None:
        """Console errors are converted to tuple."""
        result = SandboxRunResult(
            ok=False,
            console_errors=["error1", "error2"],  # type: ignore[arg-type]
        )
        assert isinstance(result.console_errors, tuple)


class TestFakeSandbox:
    """Tests for FakeSandbox test double."""

    @pytest.fixture
    def fake(self) -> FakeSandbox:
        """Create a fresh FakeSandbox for each test."""
        return FakeSandbox()

    async def test_returns_queued_sandbox_result(self, fake: FakeSandbox) -> None:
        """FakeSandbox returns pre-configured SandboxRunResult."""
        expected = SandboxRunResult(ok=True, compiled_js="bundle.js")
        fake.queue_result(expected)

        request = SandboxRunRequest(source_tsx="code")
        result = await fake.run(request)

        assert result is expected
        assert result.ok is True
        assert result.compiled_js == "bundle.js"

    async def test_records_all_requests(self, fake: FakeSandbox) -> None:
        """FakeSandbox records every request passed to run()."""
        request1 = SandboxRunRequest(source_tsx="code1")
        request2 = SandboxRunRequest(source_tsx="code2", mode="watch")

        fake.queue_result(SandboxRunResult(ok=True))
        fake.queue_result(SandboxRunResult(ok=False))

        await fake.run(request1)
        await fake.run(request2)

        assert fake.request_count == 2
        assert fake.requests[0] == request1
        assert fake.requests[1] == request2

    async def test_sequential_results(self, fake: FakeSandbox) -> None:
        """FakeSandbox returns results in queue order."""
        result1 = SandboxRunResult(ok=True, compiled_js="js1")
        result2 = SandboxRunResult(ok=False, console_errors=("error",))
        result3 = SandboxRunResult(ok=True, screenshots_png_base64=("img",))

        fake.queue_result(result1)
        fake.queue_result(result2)
        fake.queue_result(result3)

        assert (await fake.run(SandboxRunRequest(source_tsx="a"))).compiled_js == "js1"
        assert not (await fake.run(SandboxRunRequest(source_tsx="b"))).ok
        assert (await fake.run(SandboxRunRequest(source_tsx="c"))).screenshots_png_base64 == ("img",)

    async def test_raises_queued_exception(self, fake: FakeSandbox) -> None:
        """FakeSandbox raises pre-configured exception."""
        error = SandboxTimeoutError("render took too long")
        fake.queue_exception(error)

        with pytest.raises(SandboxTimeoutError) as exc_info:
            await fake.run(SandboxRunRequest(source_tsx="code"))

        assert "took too long" in str(exc_info.value)

    async def test_raises_queued_unavailable_error(self, fake: FakeSandbox) -> None:
        """FakeSandbox raises SandboxUnavailableError for network failures."""
        error = SandboxUnavailableError("connection refused")
        fake.queue_exception(error)

        with pytest.raises(SandboxUnavailableError):
            await fake.run(SandboxRunRequest(source_tsx="code"))

    async def test_raises_assertion_error_on_empty_queue(self, fake: FakeSandbox) -> None:
        """FakeSandbox raises AssertionError if run() called with empty queue."""
        with pytest.raises(AssertionError) as exc_info:
            await fake.run(SandboxRunRequest(source_tsx="code"))

        assert "queue is empty" in str(exc_info.value).lower()

    async def test_raises_assertion_error_on_unexpected_call_after_queue_exhausted(self, fake: FakeSandbox) -> None:
        """FakeSandbox raises AssertionError on third call when queue has only one item."""
        fake.queue_result(SandboxRunResult(ok=True))

        # First call succeeds
        await fake.run(SandboxRunRequest(source_tsx="code1"))

        # Second call fails with empty queue
        with pytest.raises(AssertionError) as exc_info:
            await fake.run(SandboxRunRequest(source_tsx="code2"))

        assert "queue is empty" in str(exc_info.value).lower()

    async def test_queued_exception_is_raised_as_is(self, fake: FakeSandbox) -> None:
        """FakeSandbox raises the queued exception unchanged."""
        fake.queue_exception(ValueError("invalid input"))

        with pytest.raises(ValueError, match="invalid input"):
            await fake.run(SandboxRunRequest(source_tsx="code"))

    def test_fulfills_sandbox_protocol(self) -> None:
        """FakeSandbox is a valid implementation of the Sandbox protocol."""
        fake = FakeSandbox()
        # Structural subtyping check - if this assigns, it's compatible
        sandbox: Sandbox = fake
        assert sandbox is fake


class TestSandboxExceptions:
    """Tests for sandbox domain exceptions."""

    def test_sandbox_unavailable_error_default_message(self) -> None:
        """SandboxUnavailableError has correct default message."""
        error = SandboxUnavailableError()
        assert error.detail == "Sandbox service is unavailable."
        assert error.status_code == 503
        assert error.error_code == "sandbox_unavailable"

    def test_sandbox_unavailable_error_custom_message(self) -> None:
        """SandboxUnavailableError accepts custom message."""
        error = SandboxUnavailableError("Connection refused: localhost:3001")
        assert error.detail == "Connection refused: localhost:3001"

    def test_sandbox_unavailable_error_preserves_cause(self) -> None:
        """SandboxUnavailableError can wrap an underlying exception."""
        cause = ConnectionError("Network unreachable")
        error = SandboxUnavailableError("Service down", cause=cause)
        assert error.__cause__ is cause

    def test_sandbox_timeout_error_default_message(self) -> None:
        """SandboxTimeoutError has correct default message."""
        error = SandboxTimeoutError()
        assert error.detail == "Sandbox execution timed out."
        assert error.status_code == 504
        assert error.error_code == "sandbox_timeout"

    def test_sandbox_timeout_error_custom_message(self) -> None:
        """SandboxTimeoutError accepts custom message."""
        error = SandboxTimeoutError("Execution exceeded 30 seconds")
        assert error.detail == "Execution exceeded 30 seconds"

    def test_sandbox_error_is_base_class(self) -> None:
        """SandboxError is the base for all sandbox exceptions."""
        # SandboxUnavailableError and SandboxTimeoutError inherit from SandboxError
        assert issubclass(SandboxUnavailableError, SandboxError)
        assert issubclass(SandboxTimeoutError, SandboxError)

    def test_sandbox_error_is_base_app_exception(self) -> None:
        """SandboxError inherits from BaseAppException."""
        from src.app.exceptions.base import BaseAppException

        assert issubclass(SandboxError, BaseAppException)
        assert issubclass(SandboxUnavailableError, BaseAppException)
        assert issubclass(SandboxTimeoutError, BaseAppException)
