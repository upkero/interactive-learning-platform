"""FakeSandbox: test double for the Sandbox interface.

Records every request and returns queued results or raises queued exceptions.
An unexpected call on an empty queue fails loudly with AssertionError.
"""

from collections.abc import Sequence

from src.app.contracts.sandbox.run import SandboxRunRequest, SandboxRunResult
from src.app.interfaces.sandbox import Sandbox


class FakeSandbox(Sandbox):
    """A fake implementation of the Sandbox protocol for unit tests.

    The queue holds ``SandboxRunResult`` objects and exceptions; every ``run()``
    call consumes the next item. Exceptions are raised as they were queued, so a
    test can script ``SandboxUnavailableError`` or any other failure.

    Example:
        fake = FakeSandbox()
        fake.queue_result(SandboxRunResult(ok=True, compiled_js="..."))
        fake.queue_exception(SandboxUnavailableError("connection refused"))

        result = await fake.run(request)
        assert result.ok

        with pytest.raises(SandboxUnavailableError):
            await fake.run(request)
    """

    def __init__(self, results: Sequence[SandboxRunResult | Exception] = ()) -> None:
        self._response_queue = list(results)
        self._requests: list[SandboxRunRequest] = []
        self.closed = False

    def queue_result(self, result: SandboxRunResult) -> None:
        """Queue a result to be returned by the next ``run()`` call."""
        self._response_queue.append(result)

    def queue_exception(self, exc: Exception) -> None:
        """Queue an exception to be raised by the next ``run()`` call."""
        self._response_queue.append(exc)

    async def run(self, request: SandboxRunRequest) -> SandboxRunResult:
        """Return the next queued result or raise the next queued exception."""
        self._requests.append(request)

        if not self._response_queue:
            raise AssertionError("FakeSandbox queue is empty: unexpected run() call")

        next_item = self._response_queue.pop(0)

        if isinstance(next_item, Exception):
            raise next_item

        if not isinstance(next_item, SandboxRunResult):
            raise AssertionError(f"FakeSandbox queue item is not a SandboxRunResult: {type(next_item).__name__}")

        return next_item

    @property
    def requests(self) -> tuple[SandboxRunRequest, ...]:
        """Recorded requests, in call order."""
        return tuple(self._requests)

    @property
    def request_count(self) -> int:
        """Number of recorded requests."""
        return len(self._requests)

    async def close(self) -> None:
        self.closed = True
