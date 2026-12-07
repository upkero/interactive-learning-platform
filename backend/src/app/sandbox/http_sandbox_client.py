"""HTTP adapter for the story 1.11 sandbox /run contract."""

import asyncio

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from src.app.contracts.sandbox.run import SandboxRunRequest, SandboxRunResult
from src.app.exceptions.sandbox import SandboxInvalidRequestError, SandboxTimeoutError, SandboxUnavailableError
from src.app.interfaces.sandbox.sandbox import Sandbox


class _SandboxRunResponse(BaseModel):
    model_config = ConfigDict(strict=True)

    ok: bool
    compiled_js: str | None
    console_errors: list[str]
    screenshots: list[str]
    timings: dict[str, float | list[float]]
    widget_program: dict[str, object] | None = None


class HttpSandboxClient(Sandbox):
    def __init__(self, *, client: httpx.AsyncClient, busy_retry_seconds: float = 2.0) -> None:
        self._client = client
        self._busy_retry_seconds = busy_retry_seconds

    async def run(self, request: SandboxRunRequest) -> SandboxRunResult:
        payload: dict[str, object] = {
            "param_sets": list(request.param_sets),
            "mode": request.mode,
            "labels": request.labels,
            "locale": request.locale,
            "viewport": {"w": request.viewport_width, "h": request.viewport_height},
        }
        if request.widget_program is not None:
            payload["widget_program"] = request.widget_program
        else:
            payload["source_tsx"] = request.source_tsx
        try:
            response = await self._client.post("/run", json=payload)
            if response.status_code == 503:
                await asyncio.sleep(self._busy_retry_seconds)
                response = await self._client.post("/run", json=payload)
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise SandboxTimeoutError() from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 504:
                raise SandboxTimeoutError() from exc
            if exc.response.status_code in (400, 413):
                raise SandboxInvalidRequestError() from exc
            raise SandboxUnavailableError() from exc
        except httpx.HTTPError as exc:
            raise SandboxUnavailableError() from exc
        except (TypeError, ValueError) as exc:
            raise SandboxInvalidRequestError() from exc

        try:
            data = _SandboxRunResponse.model_validate_json(response.content)
        except ValidationError as exc:
            raise SandboxUnavailableError() from exc

        return SandboxRunResult(
            ok=data.ok,
            compiled_js=data.compiled_js,
            console_errors=tuple(data.console_errors),
            screenshots_png_base64=tuple(data.screenshots),
            timings=data.timings,
            widget_program=data.widget_program,
        )

    async def close(self) -> None:
        await self._client.aclose()
