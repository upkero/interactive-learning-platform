"""Cache structured model responses while reusing production usage accounting."""

import asyncio
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import yaml
from pydantic import BaseModel

from src.app.contracts.llm.llm_message import LLMMessage
from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.llm_response import LLMResponse
from src.app.contracts.llm.structured_response import StructuredResponse
from src.app.contracts.llm.token_usage import TokenUsage
from src.app.exceptions.llm import LLMError
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.observability.usage_tracker import get_usage_tracker


class UsageRecordingLLMClient(LLMClient):
    """The wrapped application client records misses; replay usage on hits."""

    def __init__(self, inner: LLMClient, directory: Path, *, enabled: bool, namespace: str) -> None:
        self.inner = inner
        self.directory = directory
        self.enabled = enabled
        self.namespace = namespace
        self.hits = 0
        self.hits_by_purpose: Counter[str] = Counter()
        self.calls_without_usage = 0
        self.failed_calls_without_usage = 0
        self.cancelled_llm_calls = 0

    @property
    def model_name(self) -> str:
        return self.inner.model_name

    @property
    def provider_name(self) -> str:
        return self.inner.provider_name

    async def complete(self, messages: Sequence[LLMMessage]) -> LLMResponse:
        with self._track_failed_call():
            response = await self.inner.complete(messages)
        self.calls_without_usage += int(response.usage is None)
        return response

    async def _call_structured[T: BaseModel](self, request: LLMRequest, schema: type[T]) -> StructuredResponse[T]:
        with self._track_failed_call():
            response = await self.inner.complete_structured(request, schema)
        self.calls_without_usage += int(response.usage is None)
        return response

    @contextmanager
    def _track_failed_call(self) -> Iterator[None]:
        try:
            yield
        except asyncio.CancelledError:
            self.cancelled_llm_calls += 1
            self.failed_calls_without_usage += 1
            raise
        except LLMError as exc:
            self.failed_calls_without_usage += int(exc.usage is None)
            raise

    async def complete_structured[T: BaseModel](self, request: LLMRequest, schema: type[T]) -> StructuredResponse[T]:
        if not self.enabled:
            return await self._call_structured(request, schema)
        # Correlation IDs do not affect the provider request.
        payload = [
            1,
            self.namespace,
            self.provider_name,
            self.model_name,
            asdict(replace(request, metadata={})),
            schema.model_json_schema(),
        ]
        key = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
        path = self.directory / f"{key}.json"
        try:
            row = json.loads(await asyncio.to_thread(path.read_text))
        except FileNotFoundError:
            response = await self._call_structured(request, schema)
            await asyncio.to_thread(
                write_cached_response,
                path,
                {
                    "value": response.value.model_dump(mode="json"),
                    "usage": asdict(response.usage) if response.usage else None,
                },
            )
            return response
        self.hits += 1
        self.hits_by_purpose[request.purpose] += 1
        usage = TokenUsage(**row["usage"]) if row["usage"] is not None else None
        self.calls_without_usage += int(usage is None)
        if usage is not None and (tracker := get_usage_tracker()) is not None:
            tracker.add(purpose=request.purpose, model=self.model_name, usage=usage)
        return StructuredResponse(schema.model_validate(row["value"]), usage)

    async def ping(self) -> bool:
        return await self.inner.ping()

    async def close(self) -> None:
        await self.inner.close()


def write_cached_response(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(payload, handle)
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def load_prices(path: Path) -> dict[str, Any]:
    models = yaml.safe_load(path.read_text())["models"]
    if not isinstance(models, dict):
        raise ValueError(f"{path}: expected a models mapping")
    return models


def costs_by_purpose(usage: Mapping[str, Any], prices: Mapping[str, Any]) -> dict[str, float]:
    costs: dict[str, float] = {}
    for purpose, models in usage.items():
        total = 0.0
        for model, tokens in models.items():
            name = re.sub(r"-\d{8}$", "", model.removeprefix("anthropic/")).replace(".", "-")
            rate = prices.get(model, prices.get(name))
            if rate is None:
                raise ValueError(f"No price for {model}. Verify provider rates and update --prices.")
            total += sum(count * rate[kind] for kind, count in tokens.items()) / 1_000_000
        costs[purpose] = total
    return costs
