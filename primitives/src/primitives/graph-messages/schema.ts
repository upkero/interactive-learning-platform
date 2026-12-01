import { z } from "zod";
import { text, questions } from "../shared/model";
export const paramsSchema = z.object({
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
});
export type Params = z.output<typeof paramsSchema>;
