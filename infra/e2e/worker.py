"""Run the application's Celery worker with a deterministic local embedder."""

from collections.abc import Sequence
from hashlib import shake_256
from math import sqrt
from sys import argv
from unittest.mock import patch

from src.app.bootstrap import container
from src.app.embeddings import factory
from src.app.ingest.parsers.base import DocumentParser, ParsedDocument
from src.worker import celery_app


class FixtureEmbedder:
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            raw = shake_256(text.encode()).digest(factory.BGE_M3_DIMENSION)
            centered = [value - 127.5 for value in raw]
            norm = sqrt(sum(value * value for value in centered))
            vectors.append([value / norm for value in centered])
        return vectors


class UnavailableDoclingParser(DocumentParser):
    """Leave PDF and DOCX disabled in the Markdown-only stand."""

    supported_mime_types: frozenset[str] = frozenset()

    def parse(self, data: bytes, *, filename: str) -> ParsedDocument:
        raise NotImplementedError("The e2e stand accepts Markdown files")


if __name__ == "__main__":
    with (
        patch.object(factory, "get_embedder", return_value=FixtureEmbedder()),
        patch.object(container, "_build_docling_parser", return_value=UnavailableDoclingParser()),
    ):
        celery_app.worker_main(argv[1:])
