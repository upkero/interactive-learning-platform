import { z } from "zod";
import type { Constraints } from "../../core/constraints";
import { text, questions } from "../shared/model";
export const constraints: Constraints = {
  version: 1,
  rules: [
    { kind: "unique", array: "states", fields: ["id"] },
    { kind: "unique", array: "transitions", fields: ["from", "event"] },
    {
      kind: "references",
      fields: ["initial"],
      target: "states",
      targetKey: "id",
    },
    {
      kind: "references",
      array: "transitions",
      fields: ["from", "to"],
      target: "states",
      targetKey: "id",
    },
  ],
};
export const paramsSchema = z
  .object({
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
  })
  .meta({ "x-grasp-constraints": constraints });
export type Params = z.output<typeof paramsSchema>;
