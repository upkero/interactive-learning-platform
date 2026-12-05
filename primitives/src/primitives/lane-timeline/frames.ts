import { assertConstraints } from "../../core/constraints";
import type { Frame } from "../../core/types";
import { ask, finish } from "../shared/model";
import {
  paramsSchema,
  constraints,
  type Params,
  type Interval,
} from "./schema";
export interface TimelineFrame extends Frame {
  lanes: string[];
  intervals: Interval[];
  time: number;
  active?: string;
  end: number;
}
export function buildFrames(input: Params): TimelineFrame[] {
  const p = paramsSchema.parse(input);
  assertConstraints(p, constraints);
  return buildValidatedFrames(p);
}

export function buildValidatedFrames(p: Params): TimelineFrame[] {
  let lanes: string[], intervals: Interval[];
  if (p.variant === "explicit") {
    lanes = p.lanes;
    intervals = p.intervals
      .map((i) => ({ ...i }))
      .sort((a, b) => a.start - b.start || a.end - b.end);
  } else {
    lanes = p.processes.map((v) => v.id);
    const jobs = p.processes
      .map((job, i) => ({ ...job, remaining: job.duration, order: i }))
      .sort((a, b) => a.arrival - b.arrival || a.order - b.order);
    intervals = [];
    let time = 0,
      pending = 0;
    const ready: typeof jobs = [];
    const enqueue = () => {
      while (pending < jobs.length && jobs[pending].arrival <= time)
        ready.push(jobs[pending++]);
    };
    while (pending < jobs.length || ready.length) {
      if (!ready.length) time = Math.max(time, jobs[pending].arrival);
      enqueue();
      if (p.algorithm === "sjf")
        ready.sort(
          (a, b) =>
            a.remaining - b.remaining ||
            a.arrival - b.arrival ||
            a.order - b.order
        );
      const job = ready.shift()!;
      const duration =
        p.algorithm === "rr"
          ? Math.min(job.remaining, p.quantum)
          : job.remaining;
      intervals.push({
        lane: job.id,
        start: time,
        end: time + duration,
        kind: "run",
      });
      time += duration;
      job.remaining -= duration;
      enqueue();
      if (job.remaining) ready.push(job);
    }
  }
  const times = [
    ...new Set([0, ...intervals.flatMap((i) => [i.start, i.end])]),
  ].sort((a, b) => a - b);
  const end = times.at(-1)!;
  const frames: TimelineFrame[] = times.map((time, i) => {
    const active = intervals.find((v) => v.start <= time && v.end > time)?.lane;
    const nextTime = times[i + 1];
    const running =
      nextTime === undefined
        ? []
        : [
            ...new Set(
              intervals
                .filter(
                  (v) =>
                    v.kind === "run" && v.start <= nextTime && v.end > nextTime
                )
                .map((v) => v.lane)
            ),
          ];
    const next = running.length === 1 ? running[0] : undefined;
    return {
      lanes,
      intervals,
      time,
      active,
      end,
      captionKey: "lane-timeline.caption",
      captionVars: { time },
      ...(next && lanes.length > 1
        ? {
            question: ask(
              `time-${i}`,
              p.variant === "schedule"
                ? "lane-timeline.question"
                : "lane-timeline.readQuestion",
              lanes,
              next,
              { time: nextTime }
            ),
          }
        : {}),
    };
  });
  return finish(frames, p.predictQuestions);
}
