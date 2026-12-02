import { z } from "zod";
import type { Constraints } from "../../core/constraints";
import { text, questions } from "../shared/model";
export const constraints: Constraints = {
  version: 1,
  rules: [
    {
      kind: "flag",
      array: "messages",
      fields: ["channelState", "lost"],
      values: ["blocked"],
    },
    { kind: "unique", array: "nodes", fields: ["id"] },
    {
      kind: "references",
      array: "edges",
      fields: ["from", "to"],
      target: "nodes",
      targetKey: "id",
    },
    {
      kind: "references",
      array: "messages",
      fields: ["from", "to"],
      target: "nodes",
      targetKey: "id",
    },
    { kind: "distinct", array: "edges", fields: ["from", "to"] },
    { kind: "distinct", array: "messages", fields: ["from", "to"] },
    {
      kind: "linked",
      array: "messages",
      fields: ["from", "to"],
      target: "edges",
    },
  ],
};
export const paramsSchema = z
  .object({
    nodes: z
      .array(
        z.object({
          id: text("Unique node id."),
          label: text("Node caption."),
          role: z
            .enum(["client", "server", "router"])
            .optional()
            .meta({ description: "Optional network role." }),
        })
      )
      .min(2)
      .max(8)
      .meta({ description: "Network participants." }),
    edges: z
      .array(
        z.object({
          from: text("Source node id."),
          to: text("Destination node id."),
        })
      )
      .min(1)
      .max(28)
      .meta({ description: "Undirected communication links." }),
    messages: z
      .array(
        z.object({
          from: text("Sender id."),
          to: text("Receiver id."),
          label: text("Message caption."),
          channelState: z.enum(["open", "blocked"]).optional().meta({
            description:
              "Optional visible channel condition. Open guarantees delivery, blocked guarantees loss; lost must agree. Omit for arbitrary outcomes that cannot be predicted from visible facts.",
          }),
          lost: z
            .boolean()
            .default(false)
            .meta({ description: "Whether this transmission is lost." }),
        })
      )
      .min(1)
      .max(20)
      .meta({
        description: "Ordered transmissions; retries are explicit messages.",
      }),
    predictQuestions: questions,
  })
  .meta({ "x-grasp-constraints": constraints });
export type Params = z.output<typeof paramsSchema>;
