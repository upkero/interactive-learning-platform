"""Run the real pipeline on deterministic corpus parts in an isolated DB."""

import argparse
import asyncio
import hashlib
import logging
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from random import Random
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select

from evals.corpus_split import split_chapters
from evals.coverage import Chapter, read_manifest, validate_manifest
from evals.datasets_io import MANIFEST, MIN_GOLD_INTENTS, ROOT, SNAPSHOT, write_jsonl
from evals.load_library import read_snapshot, require_eval_database, verify_loaded
from evals.metrics import decision_metrics, distribution
from evals.report import digest, metadata, table, write_report
from evals.runtime import EvalContainer
from evals.usage_recording import costs_by_purpose, load_prices
from src.app.contracts.documents.part_plan import PartPlan
from src.app.contracts.documents.topic_node import TopicNode
from src.app.core.log_context import get_log_context
from src.app.ingest.part_planner import DocumentPartPlanner
from src.app.ingest.splitting import SplitLimits
from src.app.ingest.tokens import get_token_counter
from src.app.ingest.topic_tree import build_topic_tree
from src.app.models.document import Document
from src.app.models.document_part import DocumentPart
from src.app.models.user import User
from src.app.models.widget import Widget


EVAL_SPLIT_LIMITS = SplitLimits(3000, 4500)


@dataclass(frozen=True, slots=True)
class ChapterParts:
    chapter: Chapter
    outline: tuple[TopicNode, ...]
    plans: tuple[PartPlan, ...]


def plan_parts(path: Path, group: str, seed: int, limit: int | None) -> list[ChapterParts]:
    manifest = read_manifest(path)
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("\n".join(errors))
    chapter_ids = set(split_chapters(path, seed)[group])
    counter = get_token_counter()
    planner = DocumentPartPlanner(counter, EVAL_SPLIT_LIMITS)
    chapters = []
    for chapter in manifest.chapters:
        if chapter.id in chapter_ids:
            markdown = (manifest.root / chapter.path).read_text()
            outline = tuple(build_topic_tree(markdown, counter))
            plans = planner.plan(outline, {root.id for root in outline}, markdown)
            chapters.append(ChapterParts(chapter, outline, tuple(plans)))
    if limit is None:
        return chapters
    candidates = [(row.chapter.id, plan.index) for row in chapters for plan in row.plans]
    selected = set(Random(seed).sample(candidates, min(limit, len(candidates))))
    return [
        ChapterParts(
            row.chapter, row.outline, tuple(plan for plan in row.plans if (row.chapter.id, plan.index) in selected)
        )
        for row in chapters
        if any((row.chapter.id, plan.index) in selected for plan in row.plans)
    ]


class DecisionCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        fields = {
            "judge.verdict": ("widget_ref", "attempt", "accepted"),
            "quiz.check": ("type", "outcome"),
            "resolver.decision": ("decision",),
            "part.summary": ("duration_s", "stage_durations", "usage_by_model"),
        }
        event = getattr(record, "event", None)
        if event in fields:
            part_id = get_log_context().get("part_id")
            if part_id is not None:
                self.events.append(
                    {"event": event, "part_id": part_id, **{field: getattr(record, field) for field in fields[event]}}
                )


def stable_part_id(manifest_hash: str, seed: int, chapter_id: str, plan: PartPlan) -> UUID:
    source_hash = hashlib.sha256(plan.markdown.encode()).hexdigest()
    return uuid5(NAMESPACE_URL, f"grasp/solver-eval/v1/{manifest_hash}/{seed}/{chapter_id}/{plan.index}/{source_hash}")


async def provision(
    container: EvalContainer, chapter: ChapterParts, *, manifest_hash: str, seed: int
) -> list[tuple[str, UUID]]:
    part_ids = [stable_part_id(manifest_hash, seed, chapter.chapter.id, plan) for plan in chapter.plans]
    async with container.session_factory() as session, session.begin():
        if await session.scalar(select(DocumentPart.id).where(DocumentPart.id.in_(part_ids)).limit(1)) is not None:
            raise ValueError("This evaluation already has parts in the DB. Repeat on a fresh isolated database.")
        user = await session.scalar(select(User).where(User.email == "eval@grasp.local").with_for_update())
        if user is None:
            user = User(email="eval@grasp.local", password_hash="disabled", notify_email=False, monthly_limit=100000)
            session.add(user)
            await session.flush()
        if user.notify_email or user.password_hash != "disabled":
            raise ValueError("eval@grasp.local must be a dedicated disabled account with notifications off.")
        user.locale = chapter.chapter.lang
        document = Document(
            owner_id=user.id,
            title=chapter.chapter.title[:300],
            source_type="upload",
            object_key=f"eval/{chapter.chapter.id}.md",
            mime_type="text/markdown",
            size_bytes=0,
            checksum=chapter.chapter.sha256,
            status="generating",
            topic_tree=[root.to_dict() for root in chapter.outline],
        )
        session.add(document)
        await session.flush()
        quota = await container.quota_ledger.reserve(
            session, user_id=user.id, document_id=document.id, parts=len(chapter.plans)
        )
        parts = [
            DocumentPart(
                id=part_id,
                document_id=document.id,
                index=index,
                title=plan.title[:300],
                topic_ids=list(plan.topic_ids),
                source_markdown=plan.markdown,
                source_ranges=list(plan.source_ranges),
                token_count=plan.tokens,
                profile={"level": "novice", "goal": "understand", "depth": "standard"},
                quota_period_start=quota.period.start,
            )
            for index, (part_id, plan) in enumerate(zip(part_ids, chapter.plans, strict=True))
        ]
        session.add_all(parts)
        await session.flush()
        return [(f"{chapter.chapter.id}/{plan.index}", row.id) for plan, row in zip(chapter.plans, parts, strict=True)]


def summarize(events: list[dict[str, Any]], prices: dict[str, Any]) -> dict[str, Any]:
    summaries = [row for row in events if row["event"] == "part.summary"]
    stage_duration: dict[str, list[float]] = defaultdict(list)
    part_cost = []
    stage_cost: dict[str, list[float]] = defaultdict(list)
    parts = []
    for row in summaries:
        for name, duration in row["stage_durations"].items():
            stage_duration[name].append(duration)
        by_purpose = costs_by_purpose(row["usage_by_model"], prices)
        by_stage = dict.fromkeys(("main_pass", "resolver", "synthesis", "quiz"), 0.0)
        for purpose, cost in by_purpose.items():
            match purpose:
                case "main_pass":
                    stage = "main_pass"
                case "codegen" | "judge" | "describe" | "vision":
                    stage = "synthesis"
                case "quiz_gen" | "quiz_verify":
                    stage = "quiz"
                case _:
                    stage = "resolver"
            by_stage[stage] += cost
        total = sum(by_stage.values())
        part_cost.append(total)
        for stage, cost in by_stage.items():
            stage_cost[stage].append(cost)
        parts.append(
            {
                "part": row["part_id"],
                "duration_s": row["duration_s"],
                "cost_usd": total,
                "cost_by_stage_usd": by_stage,
                "usage_by_model": row["usage_by_model"],
                "stage_durations_s": row["stage_durations"],
            }
        )
    return {
        **decision_metrics(events),
        "duration_s": distribution([row["duration_s"] for row in summaries]),
        "stage_duration_s": {stage: distribution(values) for stage, values in stage_duration.items()},
        "cost_usd": distribution(part_cost),
        "stage_cost_usd": {stage: distribution(values) for stage, values in stage_cost.items()},
        "stage_share_of_total_cost": {
            stage: sum(values) / sum(part_cost) if sum(part_cost) else 0.0 for stage, values in stage_cost.items()
        },
        "parts": parts,
    }


async def run(args: argparse.Namespace) -> None:
    container = EvalContainer(cache=args.cache, no_cache=args.no_cache)
    capture = DecisionCapture()
    logger = logging.getLogger("grasp.decisions")
    old_level = logger.level
    try:
        split = split_chapters(args.manifest, args.seed)
        max_widgets = container.solver_settings.max_widgets_per_part
        if args.plan:
            for group, chapter_ids in split.items():
                parts = sum(len(row.plans) for row in plan_parts(args.manifest, group, args.seed, None))
                print(
                    f"split={group!r} chapters={len(chapter_ids)} parts={parts} "
                    f"max_widgets_per_part={max_widgets} upper_bound={parts * max_widgets}"
                )
                print(*chapter_ids)
            return
        require_eval_database()
        chapters = plan_parts(args.manifest, args.split, args.seed, args.limit)
        size = sum(len(chapter.plans) for chapter in chapters)
        if args.collect_intents is not None and size * max_widgets < MIN_GOLD_INTENTS:
            raise ValueError(f"This plan can produce at most {size * max_widgets} of {MIN_GOLD_INTENTS} intents.")
        if size < 10 and args.split == "test" and args.collect_intents is None:
            raise ValueError("Part evaluation requires at least 10 held-out parts.")
        if args.split == "test":
            await verify_loaded(container, read_snapshot(container, args.snapshot))
        else:
            async with container.session_factory() as session:
                if await session.scalar(select(Widget.id).limit(1)) is not None:
                    raise ValueError("Training requires an empty widget library.")
        # Fail before any paid generation if embeddings are unavailable.
        if args.collect_intents is None:
            await container.embedding_service.embed(["solver evaluation preflight"])
        header = metadata(container, args.manifest, args.seed, size)
        header.update(
            split=args.split,
            chapters=split[args.split],
            no_cache=args.no_cache,
            split_target_tokens=EVAL_SPLIT_LIMITS.target,
            split_max_tokens=EVAL_SPLIT_LIMITS.maximum,
            max_widgets_per_part=max_widgets,
            selected_parts_sha256=hashlib.sha256(
                "\n".join(
                    f"{row.chapter.id}/{plan.index}:{hashlib.sha256(plan.markdown.encode()).hexdigest()}"
                    for row in chapters
                    for plan in row.plans
                ).encode()
            ).hexdigest(),
        )
        if args.split == "test":
            header["snapshot_sha256"] = digest(args.snapshot)
        logger.setLevel(logging.INFO)
        logger.addHandler(capture)
        labels: list[dict[str, Any]] = []
        ids: dict[str, str] = {}
        for chapter in chapters:
            for key, part_id in await provision(container, chapter, manifest_hash=digest(args.manifest), seed=args.seed):
                ids[str(part_id)] = key
                if args.collect_intents is not None:
                    context = await container.context_loader.load(part_id)
                    result = await container.main_pass_service.run(context.to_main_pass_input())
                    for directive in result.draft.directives:
                        if directive.kind == "widget":
                            labels.append(
                                {
                                    "intent_id": f"{key}/{directive.ref}",
                                    "chapter_id": chapter.chapter.id,
                                    "intent": directive.intent,
                                    "source_span": directive.source_span,
                                    "primitive_hint": directive.primitive_hint,
                                }
                            )
                else:
                    await container.real_processing_pipeline.process(part_id)
        if args.collect_intents is not None:
            write_jsonl(args.collect_intents, [{"provenance": "main_pass", **header}, *labels])
            print(f"Wrote {len(labels)} intents for manual gold annotation")
            if len(labels) < MIN_GOLD_INTENTS:
                raise ValueError(f"MainPass produced {len(labels)} of {MIN_GOLD_INTENTS} required intents.")
            return
        events = [{**row, "part_id": ids[row["part_id"]]} for row in capture.events if row["part_id"] in ids]
        if len({row["part_id"] for row in events if row["event"] == "part.summary"}) != size:
            raise ValueError("Some parts did not publish. No complete quality report can be produced.")
        clients = (container.main_llm, container.cheap_llm, container.code_description_llm)
        if any(client is not None and client.calls_without_usage for client in clients):
            raise ValueError("The provider omitted usage for one or more calls.")
        prices = load_prices(args.prices)
        header["prices_sha256"] = digest(args.prices)
        results = summarize(events, prices)
        sections = [
            table(
                ["Metric", "Median", "p90"],
                [
                    [name, values["median"], values["p90"]]
                    for name, values in {
                        "duration (s)": results["duration_s"],
                        "cost (USD)": results["cost_usd"],
                        **{f"{stage} (s)": values for stage, values in results["stage_duration_s"].items()},
                        **{f"{stage} (USD)": values for stage, values in results["stage_cost_usd"].items()},
                    }.items()
                ],
            ),
            table(["Judge metric", "Value"], [[key, value] for key, value in results["judge"].items()]),
            table(
                ["Quiz type", "Generated", "Dropped", "Dropped rate"],
                [[key, row["generated"], row["dropped"], row["dropped_rate"]] for key, row in results["quiz"].items()],
            ),
            table(
                ["Resolver", "Count", "Share"],
                [[key, value, results["resolver_share"][key]] for key, value in results["resolver"].items()],
            ),
            table(
                ["Stage", "Share of total cost"],
                [[key, value] for key, value in results["stage_share_of_total_cost"].items()],
            ),
        ]
        print(write_report(f"part-{args.split}", args.out, header, results, sections))
    finally:
        logger.removeHandler(capture)
        logger.setLevel(old_level)
        await container.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--prices", type=Path, default=ROOT / "prices.yaml")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache")
    parser.add_argument("--out", type=Path, default=ROOT / "reports")
    parser.add_argument("--split", choices=("train", "test"), default="test")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--collect-intents", type=Path)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if args.split == "train" and (args.collect_intents is not None or args.limit is not None):
        parser.error("Training requires the full training split and the full pipeline.")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
