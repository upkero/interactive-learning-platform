import logging

import pytest

from src.app.contracts.sandbox.run import SandboxRunRequest, SandboxRunResult
from src.app.exceptions.sandbox import SandboxTimeoutError, SandboxUnavailableError
from src.app.sandbox.instrumented_sandbox import InstrumentedSandbox
from tests.support.fakes.sandbox import FakeSandbox

pytestmark = pytest.mark.unit


def request() -> SandboxRunRequest:
    return SandboxRunRequest(source_tsx="export default () => null", param_sets=({},))


class CapturedMetrics:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, float]] = []

    def observe_histogram(
        self,
        name: str,
        value: float,
        *,
        labels: dict[str, str] | None = None,
        buckets: tuple[float, ...] | None = None,
    ) -> None:
        assert buckets
        self.calls.append((name, (labels or {})["outcome"], value))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("script", "outcome"),
    [
        (SandboxRunResult(True, "code", (), ("UE5H",), {}), "success"),
        (SandboxRunResult(False, None, ("error",), (), {}), "rejected"),
        (SandboxTimeoutError(), "timeout"),
        (SandboxUnavailableError(), "unavailable"),
    ],
)
async def test_instrumented_outcome(script: SandboxRunResult | Exception, outcome: str) -> None:
    metrics = CapturedMetrics()
    fake = FakeSandbox([script])
    instrumented = InstrumentedSandbox(client=fake, logger=logging.getLogger(__name__), metrics=metrics)  # type: ignore[arg-type]
    if isinstance(script, Exception):
        with pytest.raises(type(script)):
            await instrumented.run(request())
    else:
        assert await instrumented.run(request()) == script
    assert len(metrics.calls) == 1
    assert metrics.calls[0][0:2] == ("sandbox_run_duration_seconds", outcome)
    assert metrics.calls[0][2] >= 0
    await instrumented.close()
    assert fake.closed


def test_images_preserve_sandbox_order() -> None:
    result = SandboxRunResult(ok=True, screenshots_png_base64=("light-1", "dark-1"))

    assert [image.data_base64 for image in result.images] == ["light-1", "dark-1"]
    assert all(image.media_type == "image/png" for image in result.images)
