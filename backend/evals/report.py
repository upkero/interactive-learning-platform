"""Versioned JSON and human-readable Markdown evaluation reports."""

import hashlib
import json
import subprocess
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.app.bootstrap.container import ApplicationContainer


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metadata(container: ApplicationContainer, dataset: Path, seed: int, size: int) -> dict[str, Any]:
    embeddings = container.embeddings_settings
    return {
        "date": datetime.now(ZoneInfo("Europe/Minsk")).date().isoformat(),
        "git_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "main_model": container.main_llm.model_name,
        "cheap_model": container.cheap_llm.model_name,
        "embedding_model": embeddings.provider,
        "embedding_revision": embeddings.revision,
        "dataset": dataset.name,
        "dataset_sha256": digest(dataset),
        "size": size,
        "seed": seed,
    }


def table(columns: list[str], rows: list[list[object]]) -> str:
    def line(values: Sequence[object]) -> str:
        return "| " + " | ".join(str(value).replace("|", r"\|").replace("\n", " ") for value in values) + " |"

    return "\n".join([line(columns), line(["---"] * len(columns)), *(line(row) for row in rows)])


def write_report(name: str, out: Path, header: dict[str, Any], data: dict[str, Any], sections: list[str]) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"{header['date']}-{name}"
    json_path, markdown_path = stem.with_suffix(".json"), stem.with_suffix(".md")
    if json_path.exists() or markdown_path.exists():
        raise FileExistsError(f"Report already exists: {stem}. Use a separate --out directory.")
    json_path.write_text(json.dumps({"metadata": header, **data}, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    title = f"# {name}\n\n"
    details = "\n".join(f"- **{key}** {value}" for key, value in header.items())
    markdown_path.write_text(title + details + "\n\n" + "\n\n".join(sections) + "\n")
    return json_path
