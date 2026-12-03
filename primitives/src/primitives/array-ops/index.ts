import { definePrimitive } from "../../core/definePrimitive";
import { createStepPrimitive } from "../../core/createStepPrimitive";
import { paramsSchema } from "./schema";
import { buildValidatedFrames } from "./frames";
import { Scene } from "./Scene";
const modes = ["watch", "steps", "predict"] as const;
export const arrayOps = definePrimitive({
  id: "array-ops",
  version: "1.0.0",
  title: "Array operations",
  description:
    "Bubble, insertion and selection sorting, or binary search on a sorted input copy. Shows comparisons and swaps with stable identities. Sorting supports at most twelve integers, search sixteen. Not for general programs or arbitrary array transformations.",
  paramsSchema,
  modes,
  labelKeys: [
    "array-ops.target",
    "array-ops.initial",
    "array-ops.sorted-copy",
    "array-ops.compare",
    "array-ops.swap",
    "array-ops.minimum",
    "array-ops.sorted",
    "array-ops.found",
    "array-ops.not-found",
    "array-ops.swapQuestion",
    "array-ops.minimumQuestion",
    "array-ops.searchQuestion",
    "array-ops.left",
    "array-ops.right",
    "array-ops.found-option",
    "primitive.option",
    "primitive.explanation",
  ],
  examples: [
    {
      name: "bubble-sort",
      intent: "Show bubble sorting [6, 2, 4, 1].",
      mode: "watch",
      params: { operation: "bubble", values: [6, 2, 4, 1] },
    },
    {
      name: "insertion-sort",
      intent: "Explain insertion sort step by step.",
      mode: "steps",
      params: { operation: "insertion", values: [4, 2, 3, 1] },
    },
    {
      name: "selection-sort",
      intent:
        "Predict whether a smaller element is found during selection sort.",
      mode: "predict",
      params: { operation: "selection", values: [5, 3, 4, 1] },
    },
    {
      name: "binary-search",
      intent: "Find 7 by binary search in the given integers.",
      mode: "predict",
      params: {
        operation: "binary-search",
        values: [9, 1, 7, 3, 5],
        target: 7,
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
