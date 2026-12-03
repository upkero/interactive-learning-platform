import { assertConstraints } from "../../core/constraints";
import type { Frame } from "../../core/types";
import { ask, finish } from "../shared/model";
import { paramsSchema, constraints, type Params } from "./schema";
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
  assertConstraints(p, constraints);
  return buildValidatedFrames(p);
}

export function buildValidatedFrames(p: Params): PlotFrame[] {
  const tie = "__equal__";
  const frames: PlotFrame[] = [];
  for (let i = 0; i <= p.samples; i++) {
    const ratio = i / p.samples;
    const rawX =
      p.scale === "log"
        ? p.xMin * (p.xMax / p.xMin) ** ratio
        : p.xMin + (p.xMax - p.xMin) * ratio;
    // Quantise the data, not just its label. Preserve exact endpoints and use
    // the unrounded argument for sub-cent domains where rounding leaves them.
    const rounded = Number(rawX.toFixed(2));
    const x =
      i === 0
        ? p.xMin
        : i === p.samples
          ? p.xMax
          : p.xMax - p.xMin >= 0.01 && rounded >= p.xMin && rounded <= p.xMax
            ? rounded
            : rawX;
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
            { x }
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
      captionVars: { x },
      question,
    });
  }
  return finish(frames, p.predictQuestions);
}
