"""Versioned JSON and human-readable Markdown evaluation reports."""

import hashlib
import json
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

from src.app.bootstrap.container import ApplicationContainer


def metadata(dataset: Path, seed: int, n: int, container: ApplicationContainer) -> dict[str, Any]:
    return {
        "date": date.today().isoformat(),
        "git_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "dataset": dataset.name,
        "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "n": n,
        "seed": seed,
        "main_model": container.main_llm.model_name,
        "cheap_model": container.cheap_llm.model_name,
        "embedding_model": container.embedder.model_name,
        "embedding_revision": container.embeddings_settings.revision,
    }


def write_report(name: str, header: dict[str, Any], result: dict[str, Any], out: Path, tables: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"{header['date']}-{name}"
    stem.with_suffix(".json").write_text(
        json.dumps({"metadata": header, **result}, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    lines = [f"# Solver evaluation · {name}", ""]
    lines.extend(f"- **{key}** — {value}" for key, value in header.items())
    stem.with_suffix(".md").write_text("\n".join([*lines, "", *tables, ""]), encoding="utf-8")
