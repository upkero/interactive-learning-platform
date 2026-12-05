import { assertConstraints } from "../../core/constraints";
import { finish } from "../shared/model";
import { paramsSchema, constraints, type Params } from "./schema";
import { createBst } from "./bst";
import { createAvl } from "./avl";
import { createHeap } from "./heap";
import { createBtree } from "./btree";
import { createTrace } from "./trace";
import type { TreeFrame, TreeModel } from "./model";
export type { TreeFrame, TreeNode } from "./model";
export function buildFrames(input: Params): TreeFrame[] {
  const p = paramsSchema.parse(input);
  assertConstraints(p, constraints);
  return buildValidatedFrames(p);
}

export function buildValidatedFrames(p: Params): TreeFrame[] {
  const recorder = createTrace(p.kind, () => model.snapshot());
  const model: TreeModel =
    p.kind === "bst"
      ? createBst(recorder.trace)
      : p.kind === "avl"
        ? createAvl(recorder.trace)
        : p.kind === "heap"
          ? createHeap(recorder.trace)
          : createBtree(p.order, recorder.trace);
  for (const key of p.keys) model.apply({ type: "insert", key });
  recorder.start();
  for (const [index, op] of p.operations.entries())
    recorder.operation(index, op, () => model.apply(op));
  return finish(recorder.frames, p.predictQuestions);
}
