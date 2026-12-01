import { z } from "zod";
import { text, questions } from "../shared/model";
export const paramsSchema = z.object({
  states: z
    .array(
      z.object({
        id: text("Unique state identifier."),
        label: text("State caption."),
      })
    )
    .min(2)
    .max(12)
    .meta({ description: "Finite set of states." }),
  transitions: z
    .array(
      z.object({
        from: text("Source state."),
        to: text("Destination state."),
        event: text("Triggering event."),
      })
    )
    .min(1)
    .max(40)
    .meta({
      description:
        "Deterministic transitions; each state/event pair must be unique.",
    }),
  initial: text("Initial state id."),
  events: z.array(text("Input event.")).min(1).max(40).meta({
    description:
      "Ordered event sequence; an invalid event produces an error frame and stops.",
  }),
  layout: z
    .enum(["circle", "layers"])
    .default("circle")
    .meta({ description: "Arrangement of states." }),
  predictQuestions: questions,
});
export type Params = z.output<typeof paramsSchema>;
