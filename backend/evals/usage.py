"""Disk memoization and cost recording for evaluation-only model calls."""

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import yaml
from pydantic import BaseModel

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.llm.llm_message import LLMMessage
from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.llm_response import LLMResponse
from src.app.contracts.llm.structured_response import StructuredResponse
from src.app.contracts.llm.token_usage import TokenUsage
from src.app.interfaces.llm.llm_client import LLMClient


class UsageRecordingLLMClient(LLMClient):
    def __init__(self, inner: LLMClient, cache: Path | None, prices: dict[str, Any]) -> None:
        self.inner = inner
        self.cache = cache
        self.prices = prices
        self.costs: dict[str, float] = defaultdict(float)
        self.missing_usage = 0

    @property
    def model_name(self) -> str:
        return self.inner.model_name

    @property
    def provider_name(self) -> str:
        return self.inner.provider_name

    def _record(self, purpose: str, usage: TokenUsage | None) -> None:
        if usage is None:
            self.missing_usage += 1
            return
        rates = self.prices[self.model_name]
        self.costs[purpose] += (
            sum(count * rate for count, rate in zip(asdict(usage).values(), rates, strict=True)) / 1_000_000
        )

    def _path(self, payload: dict[str, Any]) -> Path | None:
        if self.cache is None:
            return None
        encoded = json.dumps(
            [1, self.provider_name, self.model_name, payload], sort_keys=True, ensure_ascii=False
        ).encode()
        return self.cache / (hashlib.sha256(encoded).hexdigest() + ".json")

    @staticmethod
    def _write(path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            json.dump(data, stream, ensure_ascii=False)
        Path(stream.name).replace(path)

    async def complete(self, messages: Sequence[LLMMessage]) -> LLMResponse:
        path = self._path({"messages": [asdict(message) for message in messages]})
        if path is not None and path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            data["usage"] = TokenUsage(**data["usage"]) if data["usage"] is not None else None
            result = LLMResponse(**data)
        else:
            result = await self.inner.complete(messages)
            if path is not None:
                self._write(path, asdict(result))
        self._record("complete", result.usage)
        return result

    async def complete_structured[T: BaseModel](
        self,
        request: LLMRequest,
        schema: type[T],
    ) -> StructuredResponse[T]:
        payload = asdict(request)
        payload.pop("metadata")
        path = self._path({"request": payload, "schema": schema.model_json_schema()})
        if path is not None and path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            usage = TokenUsage(**data["usage"]) if data["usage"] is not None else None
            result = StructuredResponse(schema.model_validate(data["value"]), usage)
        else:
            result = await self.inner.complete_structured(request, schema)
            if path is not None:
                self._write(
                    path,
                    {
                        "value": result.value.model_dump(mode="json"),
                        "usage": asdict(result.usage) if result.usage else None,
                    },
                )
        self._record(request.purpose, result.usage)
        return result

    async def ping(self) -> bool:
        return await self.inner.ping()

    async def close(self) -> None:
        await self.inner.close()


def instrument(
    container: ApplicationContainer, *, cache: Path | None, prices_path: Path, include_vision: bool = False
) -> tuple[list[UsageRecordingLLMClient], str]:
    pricing = yaml.safe_load(prices_path.read_text(encoding="utf-8"))
    clients = [container.main_llm, container.cheap_llm]
    vision = container.code_description_llm if include_vision else None
    if vision is not None:
        clients.append(vision)
    for client in clients:
        if client.model_name not in pricing["models"]:
            raise ValueError(f"No pricing for {client.model_name} in {prices_path}")
    wrappers = [UsageRecordingLLMClient(client, cache, pricing["models"]) for client in clients]
    container.main_llm, container.cheap_llm = wrappers[:2]
    if vision is not None:
        container.code_description_llm = wrappers[2]
    return wrappers, str(pricing["checked"])
