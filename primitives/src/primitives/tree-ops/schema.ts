import { z } from "zod";
import type { Constraints } from "../../core/constraints";
import { value, questions, integer } from "../shared/model";
export const constraints: Constraints = {
  version: 1,
  rules: [{ kind: "unique", array: "keys" }],
};
export const paramsSchema = z
  .object({
    kind: z.enum(["bst", "avl", "heap", "btree"]).meta({
      description:
        "BST, AVL, min heap, or B-tree. Keys are unique; duplicate insertion and absent deletion are no-ops.",
    }),
    keys: z
      .array(value())
      .min(0)
      .max(15)
      .meta({ description: "Unique initial keys." }),
    operations: z
      .array(
        z.object({
          type: z
            .enum(["insert", "delete"])
            .meta({ description: "Set operation." }),
          key: value().meta({ description: "Key to insert or delete." }),
        })
      )
      .min(1)
      .max(6)
      .meta({ description: "Ordered operations." }),
    order: integer(
      "B-tree maximum children per node; minimum non-root keys is ceil(order/2)-1.",
      3,
      5
    ).default(3),
    predictQuestions: questions,
  })
  .meta({ "x-grasp-constraints": constraints });
export type Params = z.output<typeof paramsSchema>;
