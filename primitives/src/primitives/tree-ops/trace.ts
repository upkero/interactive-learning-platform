import { binary } from "../shared/model";
import { layout } from "./layout";
import type { TreeFrame, TreeNode, Trace, Operation } from "./model";
import type { Params } from "./schema";
export function createTrace(
  kind: Params["kind"],
  snapshot: () => TreeNode | null
) {
  let recording = false,
    operation: Operation | undefined,
    operationIndex: number | undefined;
  const frames: TreeFrame[] = [];
  function emit(
    action: string,
    phase: TreeFrame["phase"],
    focus: string[] = []
  ): TreeFrame | undefined {
    if (!recording) return undefined;
    const root = snapshot();
    const frame: TreeFrame = {
      root,
      ...layout(root),
      focus,
      phase,
      settled: phase === "initial" || phase === "result",
      captionKey: `tree-ops.${action}`,
      captionVars: { key: operation?.key ?? "", kind },
      operation,
      operationIndex,
    };
    frames.push(frame);
    return frame;
  }
  const trace: Trace = {
    compare(focus) {
      emit("compare", "compare", focus);
    },
    mutate(action, focus, change) {
      const before = emit(action, "before", focus);
      change();
      const after = emit(action, "after", focus);
      if (before && after)
        before.question = binary(
          `tree-${frames.length}`,
          "tree-ops.question",
          JSON.stringify(before.root?.keys ?? []) !==
            JSON.stringify(after.root?.keys ?? [])
        );
    },
  };
  return {
    trace,
    frames,
    start() {
      recording = true;
      emit("initial", "initial");
    },
    operation(index: number, op: Operation, apply: () => void) {
      operation = op;
      operationIndex = index;
      apply();
      emit("result", "result");
    },
  };
}
