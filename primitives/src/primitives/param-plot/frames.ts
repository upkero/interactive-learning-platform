import type { Frame } from "../../core/types";
import { ask, finish, unique } from "../shared/model";
import { paramsSchema, type Params } from "./schema";
export function evaluate(c: Params["curves"][number], x: number): number {
  const f = {
    linear: () => x,
    "n-log-n": () => x * Math.log2(x),
    quadratic: () => x * x,
    exponential: () => 2 ** x,
    throughput: () => x / (x + c.scale),
    "hit-rate": () => 1 - Math.exp(-x / c.scale),
  }[c.function];
  return c.factor * f();
}
export interface PlotFrame extends Frame {
  x: number;
  values: { id: string; value: number }[];
  winner: string;
}
export function buildFrames(input: Params): PlotFrame[] {
  const p = paramsSchema.parse(input);
  unique(p.curves.map((c) => c.id));
  if (p.xMin >= p.xMax || p.points.some((v) => v.x < p.xMin || v.x > p.xMax))
    throw new Error("Invalid plot domain.");
  // Reserved tie id cannot collide with user ids.
  const tie = "__equal__";
  if (p.curves.some((c) => c.id === tie))
    throw new Error("Reserved curve identifier.");
  const frames: PlotFrame[] = [];
  for (let i = 0; i <= p.samples; i++) {
    const ratio = i / p.samples;
    const x =
      p.scale === "log"
        ? p.xMin * (p.xMax / p.xMin) ** ratio
        : p.xMin + (p.xMax - p.xMin) * ratio;
    const values = p.curves.map((c) => ({ id: c.id, value: evaluate(c, x) }));
    const max = Math.max(...values.map((v) => v.value));
    const leaders = values.filter(
      (v) => Math.abs(v.value - max) <= 1e-9 * Math.max(1, Math.abs(max))
    );
    const winner = leaders.length > 1 ? tie : leaders[0].id;
    const question =
      p.curves.length > 1
        ? ask(
            `plot-${i}`,
            "param-plot.question",
            [...p.curves.map((c) => c.id), tie],
            winner,
            { x: Number(x.toFixed(2)) }
          )
        : undefined;
    if (question)
      question.options = question.options.map((o) =>
        o.labelVars?.value === tie
          ? { ...o, labelKey: "param-plot.tie", labelVars: undefined }
          : o
      );
    frames.push({
      x,
      values,
      winner,
      captionKey: "param-plot.caption",
      captionVars: { x: Number(x.toFixed(2)) },
      question,
    });
  }
  return finish(frames, p.predictQuestions);
}
