import { definePrimitive } from "../../core/definePrimitive";
import { createStepPrimitive } from "../../core/createStepPrimitive";
import { paramsSchema } from "./schema";
import { buildValidatedFrames } from "./frames";
import { Scene } from "./Scene";
const modes = ["watch", "steps", "predict"] as const;
export const treeOps = definePrimitive({
  id: "tree-ops",
  version: "1.0.0",
  title: "Tree operations",
  description:
    "Insert/delete unique integer keys in a BST, AVL, min heap or B-tree of order 3 to 5 (maximum children). Duplicate insertions and absent deletions are no-ops. Initial keys at most fifteen, operations at most six. Shows each rotation, sift, split and repair on the actual structure, including explicitly marked transient imbalance; completed operations satisfy the structure invariants.",
  paramsSchema,
  modes,
  labelKeys: [
    "tree-ops.replace",
    "tree-ops.collapse",
    "tree-ops.transient",
    "tree-ops.phase.initial",
    "tree-ops.phase.compare",
    "tree-ops.phase.before",
    "tree-ops.phase.after",
    "tree-ops.phase.result",
    "tree-ops.initial",
    "tree-ops.compare",
    "tree-ops.insert",
    "tree-ops.delete",
    "tree-ops.result",
    "tree-ops.question",
    "tree-ops.empty",
    "tree-ops.rotate-left",
    "tree-ops.rotate-right",
    "tree-ops.sift-up",
    "tree-ops.sift-down",
    "tree-ops.split",
    "tree-ops.borrow",
    "tree-ops.merge",

    "primitive.option",
    "primitive.explanation",
  ],
  examples: [
    {
      name: "bst-delete",
      intent: "Explain deleting a BST root with two children.",
      mode: "watch",
      params: {
        kind: "bst",
        keys: [5, 3, 7, 2, 4, 6, 8],
        operations: [{ type: "delete", key: 5 }],
      },
    },
    {
      name: "avl-rotation",
      intent: "Predict whether inserting 1 changes the root of this AVL tree.",
      mode: "predict",
      params: {
        kind: "avl",
        keys: [3, 2],
        operations: [{ type: "insert", key: 1 }],
      },
    },
    {
      name: "min-heap",
      intent: "Explain min-heap insertion and deletion.",
      mode: "steps",
      params: {
        kind: "heap",
        keys: [3, 8, 5],
        operations: [
          { type: "insert", key: 1 },
          { type: "delete", key: 3 },
        ],
      },
    },
    {
      name: "btree-split",
      intent: "Show a B-tree split and deletion for order 3.",
      mode: "predict",
      params: {
        kind: "btree",
        order: 3,
        keys: [1, 2],
        operations: [
          { type: "insert", key: 3 },
          { type: "insert", key: 4 },
          { type: "delete", key: 1 },
        ],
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
