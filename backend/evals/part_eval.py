"""Run the real processing pipeline on a seeded corpus split in an evaluation DB."""

import argparse
import asyncio
import hashlib
import json
import logging
from pathlib import Path
from random import Random
from time import perf_counter
from typing import Any
from uuid import UUID

import yaml
from sqlalchemy import select

from src.app.bootstrap.container import ApplicationContainer
from src.app.core.log_context import get_log_context
from src.app.models.document import Document
from src.app.models.document_part import DocumentPart
from src.app.models.user import User
from src.app.models.user_material import UserMaterial
from src.app.models.widget import Widget

from .load_library import read_snapshot, snapshot_rows
from .metrics import decision_metrics, distribution, share
from .report import metadata, write_report
from .usage import UsageRecordingLLMClient, instrument

EVALS = Path(__file__).parent
COST_GROUPS = ("main_pass", "resolver", "synthesis", "quiz", "other")


class Decisions(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        event = getattr(record, "event", None)
        if event in {"judge.verdict", "quiz.check", "resolver.decision", "part.summary"}:
            fields = vars(record).copy()
            fields["part_id"] = get_log_context().get("part_id") or fields.get("part_id")
            self.events.append(fields)


async def queue_part(container: ApplicationContainer, chapter: dict[str, Any], body: str) -> UUID:
    source = body.encode()
    async with container.session_factory() as session, session.begin():
        user = await session.scalar(select(User).where(User.email == "eval@grasp.local").with_for_update())
        if user is None:
            user = User(email="eval@grasp.local", password_hash="!", notify_email=False, monthly_limit=100000)
            session.add(user)
        if user.notify_email or user.monthly_limit < 1000:
            raise ValueError("Evaluation account must have notifications disabled and a dedicated quota")
        user.locale = chapter["lang"]
        await session.flush()
        document = Document(
            owner_id=user.id,
            title=chapter["title"],
            source_type="upload",
            object_key=f"eval/{chapter['id']}.md",
            mime_type="text/markdown",
            size_bytes=len(source),
            checksum=hashlib.sha256(source).hexdigest(),
            status="generating",
        )
        session.add(document)
        await session.flush()
        session.add(UserMaterial(user_id=user.id, document_id=document.id, role="owner"))
        quota = await container.quota_ledger.reserve(session, user_id=user.id, document_id=document.id, parts=1)
        part = DocumentPart(
            document_id=document.id,
            index=0,
            title=chapter["title"],
            topic_ids=[],
            source_markdown=body,
            token_count=max(1, len(body) // 4),
            quota_period_start=quota.period.start,
        )
        session.add(part)
        await session.flush()
        return part.id


def cost_groups(clients: list[UsageRecordingLLMClient]) -> dict[str, float]:
    groups = dict.fromkeys(COST_GROUPS, 0.0)
    for client in clients:
        for purpose, cost in client.costs.items():
            if purpose == "main_pass":
                group = "main_pass"
            elif purpose in {"codegen", "judge"}:
                group = "synthesis"
            elif purpose in {"quiz_gen", "quiz_verify"}:
                group = "quiz"
            elif purpose in {"rerank", "config_build", "config_fix", "config_check", "describe"}:
                group = "resolver"
            else:
                group = "other"
            groups[group] += cost
    return groups


async def run(args: argparse.Namespace) -> None:
    split = json.loads(args.split.read_text(encoding="utf-8"))
    manifest = args.manifest.read_bytes()
    if split["manifest_sha256"] != hashlib.sha256(manifest).hexdigest():
        raise ValueError("Corpus manifest differs from the split")
    chapters = {row["id"]: row for row in yaml.safe_load(manifest)["chapters"]}
    chapter_ids = sorted(split[args.partition])
    if len(chapter_ids) != len(set(chapter_ids)) or len(chapter_ids) < args.count:
        raise ValueError("Need distinct corpus chapters for the requested sample")
    selected = Random(args.seed).sample(chapter_ids, args.count)
    container = ApplicationContainer()
    capture = Decisions()
    journal = logging.getLogger("grasp.decisions")
    previous_level = journal.level
    journal.addHandler(capture)
    journal.setLevel(logging.INFO)
    try:
        snapshot_hash = None
        async with container.session_factory() as session:
            if args.partition == "train":
                if await session.scalar(select(Widget.id).limit(1)) is not None:
                    raise ValueError("The training run requires an empty widget library")
            else:
                if await snapshot_rows(session) != read_snapshot(args.snapshot):
                    raise ValueError("The active library differs from the evaluation snapshot")
                snapshot_hash = hashlib.sha256(args.snapshot.read_bytes()).hexdigest()
        clients, checked = instrument(
            container, cache=None if args.no_cache else EVALS / ".cache", prices_path=args.prices, include_vision=True
        )
        pipeline = container.real_processing_pipeline
        results = []
        all_events = []
        for chapter_id in selected:
            chapter = chapters[chapter_id]
            source = (args.manifest.parent / chapter["path"]).read_bytes()
            if hashlib.sha256(source).hexdigest() != chapter["sha256"]:
                raise ValueError(f"Corpus content differs from manifest: {chapter_id}")
            part_id = await queue_part(container, chapter, source.decode())
            capture.events.clear()
            for client in clients:
                client.costs.clear()
                client.missing_usage = 0
            started = perf_counter()
            await pipeline.process(part_id)
            events = [event for event in capture.events if event["part_id"] == str(part_id)]
            summary = next((event for event in events if event["event"] == "part.summary"), None)
            if summary is None:
                raise RuntimeError(f"Chapter {chapter_id} did not publish (part {part_id})")
            costs = cost_groups(clients)
            missing_usage = sum(client.missing_usage for client in clients)
            results.append(
                {
                    "chapter_id": chapter_id,
                    "duration_s": summary["duration_s"],
                    "elapsed_s": perf_counter() - started,
                    "stages_s": summary["stage_durations"],
                    "cost_usd": sum(costs.values()) if not missing_usage else None,
                    "cost_groups": costs,
                    "missing_usage_calls": missing_usage,
                }
            )
            all_events.extend(events)
        stages = sorted({stage for result in results for stage in result["stages_s"]})
        priced = [row for row in results if row["cost_usd"] is not None]
        total_cost = sum(row["cost_usd"] for row in priced)
        summary = {
            **decision_metrics(all_events),
            "duration_s": distribution([row["duration_s"] for row in results]),
            "stages_s": {
                stage: distribution([row["stages_s"][stage] for row in results if stage in row["stages_s"]])
                for stage in stages
            },
            "cost_usd": distribution([row["cost_usd"] for row in priced]),
            "priced_parts": len(priced),
            "cost_share": {
                group: share(sum(row["cost_groups"][group] for row in priced), total_cost) for group in COST_GROUPS
            },
        }
        header = metadata(args.split, args.seed, len(results), container)
        header.update(
            prices_checked=checked,
            partition=args.partition,
            manifest_sha256=split["manifest_sha256"],
            response_cache=not args.no_cache,
            initial_library_sha256=snapshot_hash,
        )
        lines = ["| Metric | Value |", "| --- | --- |"]
        lines.extend(f"| {key} | `{json.dumps(value, ensure_ascii=False)}` |" for key, value in summary.items())
        write_report(f"part-{args.partition}", header, {"metrics": summary, "parts": results}, args.out, lines)
    finally:
        journal.removeHandler(capture)
        journal.setLevel(previous_level)
        await container.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=EVALS / "corpus/manifest.yaml")
    parser.add_argument("--split", type=Path, default=EVALS / "datasets/split.json")
    parser.add_argument("--snapshot", type=Path, default=EVALS / "datasets/library_snapshot.jsonl")
    parser.add_argument("--partition", choices=["train", "test"], default="test")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--prices", type=Path, default=EVALS / "prices.yaml")
    parser.add_argument("--out", type=Path, default=EVALS / "reports")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument(
        "--evaluation-db",
        action="store_true",
        required=True,
        help="Confirm that the configured DB belongs to this evaluation run",
    )
    args = parser.parse_args()
    if args.count < 10:
        parser.error("--count must be at least 10")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
