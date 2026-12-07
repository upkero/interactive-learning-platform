"""Check the 1.11 HTTP contract without a browser or a paid model."""

import json

import httpx
import pytest

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.sandbox.run import SandboxRunRequest
from src.app.exceptions.sandbox import SandboxInvalidRequestError, SandboxTimeoutError, SandboxUnavailableError
from src.app.sandbox.http_sandbox_client import HttpSandboxClient
from src.app.services.solver.codegen.schemas import JudgeVerdict
from tests.support.fakes.codegen import create_sample_request, create_valid_widget
from tests.support.fakes.llm.llm_client import FakeLLMClient

pytestmark = pytest.mark.unit


def _run_result() -> dict[str, object]:
    return {
        "ok": True,
        "compiled_js": "compiled.js",
        "console_errors": [],
        "screenshots": ["light-1", "light-2", "dark-1"],
        "timings": {"render_ms": [3, 4, 5], "total_ms": 20},
    }


async def test_container_codegen_uses_the_story_1_11_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    draft = create_valid_widget()
    request = create_sample_request()
    llm = FakeLLMClient(structured=[draft, JudgeVerdict(accept=True)])
    seen: list[httpx.Request] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        seen.append(http_request)
        return httpx.Response(200, json=_run_result())

    http = httpx.AsyncClient(base_url="http://sandbox:3001", transport=httpx.MockTransport(handler))
    monkeypatch.setattr("src.app.bootstrap.container.httpx.AsyncClient", lambda **kwargs: http)
    container = ApplicationContainer()
    monkeypatch.setitem(container.__dict__, "main_llm", llm)
    try:
        result = await container.code_generator.generate(request)
    finally:
        await container.close()

    assert result is not None and result.compiled_js == "compiled.js"
    assert result.attempts == 1
    assert [item.purpose for item in llm.requests] == ["codegen", "judge"]
    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert seen[0].url.path == "/run"
    assert json.loads(seen[0].content) == {
        "source_tsx": draft.source_tsx,
        "param_sets": draft.param_sets(),
        "mode": request.mode,
        "labels": draft.labels,
        "locale": request.locale,
        "viewport": {"w": 800, "h": 500},
    }
    assert http.is_closed


async def test_retries_once_when_sandbox_is_busy() -> None:
    responses = iter((httpx.Response(503), httpx.Response(200, json=_run_result())))
    async with httpx.AsyncClient(
        base_url="http://sandbox:3001", transport=httpx.MockTransport(lambda _request: next(responses))
    ) as http:
        client = HttpSandboxClient(client=http, busy_retry_seconds=0)
        result = await client.run(SandboxRunRequest(source_tsx="code", param_sets=({},)))

    assert result.screenshots_png_base64 == ("light-1", "light-2", "dark-1")
    assert result.timings == {"render_ms": [3, 4, 5], "total_ms": 20}


@pytest.mark.parametrize("status_code", [503, 500])
async def test_service_failure_maps_to_unavailable(status_code: int) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code)

    async with httpx.AsyncClient(base_url="http://sandbox:3001", transport=httpx.MockTransport(handler)) as http:
        client = HttpSandboxClient(client=http, busy_retry_seconds=0)
        with pytest.raises(SandboxUnavailableError):
            await client.run(SandboxRunRequest(source_tsx="code", param_sets=({},)))

    assert calls == (2 if status_code == 503 else 1)


async def test_transport_timeout_maps_to_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("sandbox did not answer", request=request)

    async with httpx.AsyncClient(base_url="http://sandbox:3001", transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(SandboxTimeoutError):
            await HttpSandboxClient(client=http).run(SandboxRunRequest(source_tsx="code", param_sets=({},)))


async def test_invalid_http_response_is_unavailable() -> None:
    response = {**_run_result(), "screenshots": "missing frames"}
    async with httpx.AsyncClient(
        base_url="http://sandbox:3001",
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=response)),
    ) as http:
        with pytest.raises(SandboxUnavailableError):
            await HttpSandboxClient(client=http).run(SandboxRunRequest(source_tsx="code", param_sets=({},)))


async def test_sandbox_deadline_response_maps_to_timeout_without_a_retry() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(504, json={"error": "timeout", "timings": {"total_ms": 30_000}})

    async with httpx.AsyncClient(base_url="http://sandbox:3001", transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(SandboxTimeoutError):
            await HttpSandboxClient(client=http).run(SandboxRunRequest(source_tsx="code"))

    assert len(seen) == 1
    assert json.loads(seen[0].content)["param_sets"] == [{}]


@pytest.mark.parametrize("status", [400, 413])
async def test_rejected_http_request_maps_to_invalid_input(status: int) -> None:
    async with httpx.AsyncClient(
        base_url="http://sandbox:3001", transport=httpx.MockTransport(lambda _: httpx.Response(status))
    ) as http:
        with pytest.raises(SandboxInvalidRequestError):
            await HttpSandboxClient(client=http).run(SandboxRunRequest(source_tsx="code"))


async def test_sandbox_widget_error_preserves_the_failed_run() -> None:
    response = {
        "ok": False,
        "compiled_js": "code",
        "console_errors": ["widget failed"],
        "screenshots": [],
        "timings": {"total_ms": 24},
    }
    async with httpx.AsyncClient(
        base_url="http://sandbox:3001", transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    ) as http:
        result = await HttpSandboxClient(client=http).run(SandboxRunRequest(source_tsx="code"))

    assert not result.ok
    assert result.console_errors == ("widget failed",)
