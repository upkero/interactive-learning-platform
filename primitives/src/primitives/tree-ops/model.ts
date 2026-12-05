import type { Frame } from "../../core/types";
import type { Params } from "./schema";
export interface BinaryNode {
  key: number;
  left: BinaryNode | null;
  right: BinaryNode | null;
}
export interface Link {
  get: () => BinaryNode | null;
  set: (node: BinaryNode | null) => void;
}
export interface TreeNode {
  id: string;
  keys: number[];
  children: TreeNode[];
}
export interface TreeFrame extends Frame {
  root: TreeNode | null;
  positions: { id: string; x: number; y: number; parent?: string }[];
  width: number;
  height: number;
  focus: string[];
  phase: "initial" | "compare" | "before" | "after" | "result";
  /** Intermediate snapshots can be unbalanced or under/overfull. All remain
   * connected, ordered structures; full invariants hold at operation boundaries. */
  settled: boolean;
  operation?: Params["operations"][number];
  operationIndex?: number;
}

export type Operation = Params["operations"][number];
export interface TreeModel {
  apply(operation: Operation): void;
  snapshot(): TreeNode | null;
}
export interface Trace {
  compare(focus: string[]): void;
  mutate(action: string, focus: string[], change: () => void): void;
}
export function childLink(n: BinaryNode, side: "left" | "right"): Link {
  return {
    get: () => n[side],
    set: (v) => {
      n[side] = v;
    },
  };
}
