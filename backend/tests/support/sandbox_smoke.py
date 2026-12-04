"""Run from the worker image on sandbox_net without a database or paid API."""

import asyncio
import base64
import os
from collections import Counter
from struct import unpack
from time import perf_counter

import httpx

from src.app.contracts.sandbox.run import SandboxRunRequest
from src.app.exceptions.sandbox import SandboxTimeoutError
from src.app.sandbox.http_sandbox_client import HttpSandboxClient

WIDGET = "export default function Widget({params}) { return <div>{params.value ?? 'ready'}</div> }"
QUEUED_WIDGET = "await new Promise(resolve => setTimeout(resolve, 300));\n" + WIDGET
DEADLINE_SECONDS = 3

JSON_WIDGET = {
    "version": 2,
    "frames": [
        {
            "nodes": [
                {
                    "kind": "heading",
                    "text": {
                        "key": "value",
                        "fallback": "Value: {value}",
                        "values": {"value": {"param": "value", "fallback": "ready"}},
                    },
                }
            ],
        }
    ],
}


async def check_pngs(client: HttpSandboxClient, request: SandboxRunRequest, count: int) -> None:
    result = await client.run(request)
    assert result.ok, result.console_errors
    assert not result.console_errors
    assert result.widget_program == request.widget_program
    if request.widget_program is not None:
        assert result.compiled_js is None
    assert len(result.images) == count
    for image in result.images:
        png = base64.b64decode(image.data_base64)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert unpack(">II", png[16:24]) == (request.viewport_width, request.viewport_height)


async def check_queue(http: httpx.AsyncClient) -> None:
    payload = {
        "source_tsx": QUEUED_WIDGET,
        "param_sets": [{}],
        "mode": "watch",
        "labels": {},
        "locale": "en",
    }
    replies = await asyncio.gather(*(http.post("/run", json=payload) for _ in range(12)))
    statuses = Counter(reply.status_code for reply in replies)
    assert statuses == {200: 10, 503: 2}, statuses
    for reply in replies:
        body = reply.json()
        if reply.status_code == 503:
            assert body == {"error": "busy"}, body
        else:
            assert body["ok"] and not body["console_errors"], body["console_errors"]
            assert len(body["screenshots"]) == 2
    print(f"Worker sandbox smoke: 12 concurrent requests: {dict(sorted(statuses.items()))}")


async def main() -> None:
    url = os.getenv("SANDBOX_SMOKE_URL", "http://sandbox:3001")
    deadline_url = os.getenv("SANDBOX_SMOKE_DEADLINE_URL", "http://sandbox-deadline:3001")
    async with httpx.AsyncClient(base_url=url, timeout=35) as http:
        assert (await http.get("/health")).json() == {"status": "ok"}
        client = HttpSandboxClient(client=http)
        await check_pngs(
            client,
            SandboxRunRequest(source_tsx=WIDGET, param_sets=({"value": "one"}, {"value": "two"}, {"value": "three"})),
            4,
        )
        started = perf_counter()
        await check_pngs(
            client,
            SandboxRunRequest(
                widget_program=JSON_WIDGET,
                param_sets=({"value": "one"}, {"value": "two"}, {"value": "three"}),
                mode="steps",
                locale="en",
            ),
            4,
        )
        elapsed = perf_counter() - started
        assert elapsed < 10, elapsed
        print(f"Worker sandbox smoke: JSON v2 round-trip, 4 PNGs in {elapsed:.3f}s")
        for width, height in ((1, 1), (1920, 1080)):
            await check_pngs(
                client, SandboxRunRequest(source_tsx=WIDGET, viewport_width=width, viewport_height=height), 2
            )
        result = await client.run(
            SandboxRunRequest(source_tsx='export default function Widget() { throw Error("boom"); }')
        )
        assert not result.ok and result.compiled_js is not None
        assert any("boom" in error for error in result.console_errors)
        print("Worker sandbox smoke: 4 PNGs, viewport boundaries, parameterless widgets, runtime error")
        await check_queue(http)

    async with httpx.AsyncClient(base_url=deadline_url, timeout=10) as http:
        client = HttpSandboxClient(client=http)
        await check_pngs(client, SandboxRunRequest(source_tsx=WIDGET), 2)
        started = perf_counter()
        try:
            await client.run(SandboxRunRequest(source_tsx="export default function Widget() { while (true) {} }"))
        except SandboxTimeoutError as exc:
            elapsed = perf_counter() - started
            assert isinstance(exc.__cause__, httpx.HTTPStatusError)
            assert exc.__cause__.response.status_code == 504
            assert exc.__cause__.response.json()["error"] == "timeout"
            assert DEADLINE_SECONDS - 0.1 <= elapsed < DEADLINE_SECONDS + 1, elapsed
            print(f"Worker sandbox smoke: HTTP 504 in {elapsed:.3f}s")
        else:
            raise AssertionError("The sandbox did not report the HTTP deadline")
        await check_pngs(client, SandboxRunRequest(source_tsx=WIDGET), 2)
        print("Worker sandbox smoke: next request rendered successfully")


if __name__ == "__main__":
    asyncio.run(main())
