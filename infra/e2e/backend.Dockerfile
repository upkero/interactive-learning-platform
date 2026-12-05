FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app \
    PATH=/app/.venv/bin:$PATH TIKTOKEN_CACHE_DIR=/app/.cache/tiktoken

COPY backend/pyproject.toml backend/uv.lock ./
# The e2e uploads are Markdown and the stand uses deterministic embeddings.
RUN uv export --frozen --no-dev --no-emit-project --prune docling --prune torch --prune torchvision -o /tmp/e2e-requirements.txt && \
    uv venv && uv pip sync --no-cache /tmp/e2e-requirements.txt && \
    python -c 'import tiktoken; tiktoken.get_encoding("o200k_base")'

COPY backend/alembic.ini ./
COPY backend/migrations/ migrations/
COPY backend/src/ src/
COPY backend/resources/ resources/
COPY infra/e2e/worker.py infra/e2e/catalog.json ./

RUN useradd --uid 1001 --no-create-home appuser
USER appuser

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
