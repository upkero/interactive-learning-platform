# Architecture

Layered architecture with strict inward dependency rule: outer layers depend on inner, never the reverse.

```
┌─────────────────────────────────────────────────────┐
│         api/v1  (HTTP)      seed  (CLI demo data)   │
├─────────────────────────────────────────────────────┤
│                    services  (business logic)       │
├─────────────────────────────────────────────────────┤
│        repositories          llm  (clients)         │
├─────────────────────────────────────────────────────┤
│                    interfaces  (ABC)                │
├─────────────────────────────────────────────────────┤
│          contracts          models  (ORM)           │
├─────────────────────────────────────────────────────┤
│          core / exceptions / bootstrap              │
└─────────────────────────────────────────────────────┘
```

## Layer responsibilities

### `contracts/`

Internal DTOs passed between layers. Use frozen `dataclass` with `slots=True` — lightweight, hashable, no framework dependency.

```python
@dataclass(frozen=True, slots=True)
class LLMMessage:
    role: LLMRole
    content: str
```

Rule: contracts never import from `schemas/`, `api/`, or `services/`.

---

### `schemas/`

Pydantic `BaseModel` classes that live at the HTTP boundary. Used for request parsing and response serialization only. Never passed into services or repositories — convert to contracts at the router level.

```python
class ChatRequest(BaseModel):
    messages: list[MessageSchema]


# In router:
messages = [LLMMessage(role=m.role, content=m.content) for m in body.messages]
response = await service.complete(messages)
return ChatResponse(content=response.content)
```

---

### `models/`

SQLAlchemy ORM models. Represent database tables. Never returned from repositories as-is — map to contracts before crossing the repository boundary.

---

### `interfaces/`

Abstract base classes (ABC) that define the contracts between layers. Services depend on interfaces, not concrete implementations. This enables swapping implementations (real vs stub vs test double) without touching service code.

```python
class LLMClient(ABC):
    @abstractmethod
    async def complete(self, messages: Sequence[LLMMessage]) -> LLMResponse: ...
```

---

### `repositories/`

All database I/O lives here. Repositories receive and return `contracts` objects (never ORM models or schemas). A repository knows about the DB session; services do not.

Rules:
- every repository conforms to a protocol from `interfaces/repositories/` — mypy strict verifies that real implementations and their test fakes never drift apart;
- repositories never call `commit`/`rollback` (the caller owns the transaction); only `flush` when a generated id is required;
- `IntegrityError` is translated into a domain exception from `exceptions/<area>.py`.

---

### `seed/`

CLI entry points of `python -m src.cli` (see `src/cli.py`): idempotent demo seeding and primitives-catalog sync.

| Module                  | Purpose                                                                       |
| ----------------------- | ----------------------------------------------------------------------------- |
| `dev_seed.py`           | `seed-dev` — demo users, documents, parts and widgets (safe to run repeatedly) |
| `primitives_seed.py`    | `seed-primitives` — upsert the catalog published by `@grasp/primitives`        |
| `embeddings.py`         | Deterministic hash-based fake embeddings for `--fake-embeddings`              |

JSON fixtures of the demo dataset live in `backend/tests/support/fixtures/seed/` (per the task spec). The `seed` profile in `infra/compose.yml` mounts that directory into the runtime image at the same path, so the containerised seed command finds them without shipping test assets inside `src/`.

---

### `llm/`

Concrete LLM client implementations (`OpenAICompatibleLLMClient`), the factory that wires settings → raw SDK client → our wrapper, and `Skill` definitions (named system-prompt templates).

The factory is the only place where `AsyncOpenAI` is instantiated.

---

### `services/`

Business logic. Orchestrates repositories and LLM clients via their interfaces. A service never touches HTTP (no `Request`, no `Response`) and never touches SQL directly.

---

### `api/v1/`

HTTP layer only. Routers validate incoming schemas, call services, and return response schemas. Exception handlers translate app exceptions to JSON. Middleware adds `X-Request-ID` propagation.

```
api/v1/
├── router.py            # top-level APIRouter, includes sub-routers
├── routers/             # one file per feature (health.py, chat.py, ...)
├── dependencies/        # FastAPI Depends helpers (get_container, get_db_session)
├── middleware/          # request_id middleware
└── exception_handlers.py
```

---

### `core/`

Cross-cutting infrastructure with no business logic.

| Module                | Purpose                                        |
| --------------------- | ---------------------------------------------- |
| `settings/app.py`     | `Settings` — root env config                   |
| `settings/logging.py` | `LoggingSettings` — `LOG_*` prefix             |
| `settings/llm.py`     | `LLMSettings` + optional per-skill overrides   |
| `logging.py`          | JSON / text formatter setup, request_id filter |
| `request_id.py`       | `ContextVar`-based request ID store            |

---

### `exceptions/`

Typed exception hierarchy. All app exceptions inherit `BaseAppException` which carries `status_code`, `error_code`, and `detail`. The exception handler in `api/v1/` converts them to a uniform JSON error envelope.

```json
{
  "detail": "LLM provider request failed.",
  "error_code": "llm_generation_error"
}
```

---

### `bootstrap/`

`ApplicationContainer` is the manual DI container. Dependencies are `cached_property` fields — instantiated once on first access. The container is stored on `app.state.container` and closed on lifespan shutdown.

```python
class ApplicationContainer:
    @cached_property
    def main_llm(self) -> LLMClient:
        return InstrumentedLLMClient(
            client=create_llm_client(self.llm_settings),
            logger=getLogger("grasp.llm"),
            metrics=self.metrics_collector,
        )

    @cached_property
    def cheap_llm(self) -> LLMClient:
        return InstrumentedLLMClient(
            client=create_llm_client(self.cheap_llm_overrides.resolve(self.llm_settings)),
            logger=getLogger("grasp.llm.cheap"),
            metrics=self.metrics_collector,
        )
```

Two LLM profiles are exposed this way: `main_llm` for the resolver's heavy
passes and `cheap_llm` for light tasks (`LLM_CHEAP_*` overrides on top of
the main profile). Reach them via `ContainerDep` and `container.main_llm`
instead of reaching into `app.state` directly.

---

## Worker, queues and recovery

Celery consumes `maintenance`, `parts.high`, then `parts`. The Redis transport
preserves this order despite Kombu 5.6 using an unordered active-queue set;
see [ADR-0011](../../docs/adr/0011-celery-redis-queue-order.md). Results are
not persisted, acknowledgement is late and prefetch is one. `process_part`
uses soft/hard limits of 300/330 seconds; `parse_document` has 600/660 seconds
and is registered with an explicit placeholder until story 1.9. The real part
pipeline and pending-widget finisher arrive in 2.7.

Each synchronous Celery task calls `run_async`, which creates and closes its
own container and event loop. Part state changes use conditional repository
transitions; duplicate delivery therefore does not start another attempt.
Every minute beat schedules a short-lived watchdog tick. It locks batches with
`SKIP LOCKED`, isolates individual failures with savepoints, retries a stuck
active part once and refunds exhausted parts in the same transaction. Queued
parts and uploaded documents older than 30 minutes are re-enqueued; dispatch
happens only after commit. Publishing or failing a part records its terminal
progress and any generation completion in the same PostgreSQL transaction as
the part, document, and quota updates. Workers and the watchdog relay these
outbox entries in order under the document lock. A stable event ID makes an
interrupted Redis append safe to retry. Worker metric export is deferred to
story 1.8.

Generation start records the first scoped generation index in PostgreSQL.
New runs use the Redis stream `progress:{document_id}:{generation_start_index}`
with the usual progress TTL. Starting another run leaves earlier streams intact.
An SSE cursor for a scoped stream has the form
`{generation_start_index}:{redis_stream_id}`. Reconnection with a cursor from
another run starts the current stream at its beginning. Existing parsing and
pre-deployment generations continue to use the document stream and its numeric
Redis cursor. The relay uses the stored cutoff to route queued events to the
stream of the run that produced them.

## Adding a new feature

1. Add a `contracts/` DTO if you need a new internal data shape.
2. Add a `schemas/` request/response model for the HTTP surface.
3. Add an `interfaces/` ABC if you have a new external dependency.
4. Implement it in `repositories/` (DB) or `llm/` (LLM).
5. Wire business logic in `services/`.
6. Expose it in `api/v1/routers/` — schema in, contract out, service call in between.
7. Register the new service/repo in `bootstrap/container.py`.
