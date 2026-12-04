import { definePrimitive } from "../../core/definePrimitive";
import { createStepPrimitive } from "../../core/createStepPrimitive";
import { paramsSchema } from "./schema";
import { buildValidatedFrames } from "./frames";
import { Scene } from "./Scene";
const modes = ["watch", "predict"] as const;
export const paramPlot = definePrimitive({
  id: "param-plot",
  version: "1.0.0",
  title: "Parameterized curves",
  description:
    "Compare one to four whitelisted linear, n-log-n, quadratic, exponential, saturation throughput or cache hit-rate curves. Horizontal linear/log scale, positive argument domain 1 to 20; vertical scale is linear. Watch and predict only; no executable formulas or arbitrary functions.",
  paramsSchema,
  modes,
  labelKeys: [
    "param-plot.caption",
    "param-plot.question",
    "param-plot.tie",
    "param-plot.legend",
    "param-plot.points",
    "primitive.option",
    "primitive.explanation",
  ],
  examples: [
    {
      name: "complexity",
      intent: "Compare O(n), O(n log n) and O(n squared).",
      mode: "predict",
      params: {
        curves: [
          { id: "A", label: "O(n)", function: "linear" },
          { id: "B", label: "O(n log n)", function: "n-log-n" },
          { id: "C", label: "O(n²)", function: "quadratic" },
        ],
        xMin: 1,
        xMax: 10,
      },
    },
    {
      name: "cache-hit-rate",
      intent:
        "Show how cache hit rate grows with capacity in a saturation model.",
      mode: "watch",
      params: {
        curves: [
          {
            id: "cache",
            label: "Cache hit rate",
            function: "hit-rate",
            scale: 4,
          },
        ],
        xMin: 1,
        xMax: 20,
        points: [{ x: 10, label: "10" }],
      },
    },
  ],
  component: createStepPrimitive({
    buildFrames: buildValidatedFrames,
    Scene,
    modes,
    paramsSchema,
  }),
});
