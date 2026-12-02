import { z } from "zod";
import type { Constraints } from "../../core/constraints";
import { integer, questions, text } from "../shared/model";
export const constraints: Constraints = {
  version: 1,
  rules: [
    { kind: "unique", array: "curves", fields: ["id"] },
    {
      kind: "forbidden",
      array: "curves",
      fields: ["id"],
      values: ["__equal__"],
    },
    { kind: "less", lower: "xMin", upper: "xMax" },
    {
      kind: "range",
      array: "points",
      fields: ["x"],
      lower: "xMin",
      upper: "xMax",
    },
  ],
  defaults: { xMin: 1, xMax: 10 },
};
export const paramsSchema = z
  .object({
    curves: z
      .array(
        z.object({
          id: text("Unique curve identifier."),
          label: text("Displayed legend label."),
          function: z
            .enum([
              "linear",
              "n-log-n",
              "quadratic",
              "exponential",
              "throughput",
              "hit-rate",
            ])
            .meta({
              description: "Whitelisted function; no executable expressions.",
            }),
          factor: z
            .number()
            .min(0.01)
            .max(10)
            .default(1)
            .meta({ description: "Positive multiplier." }),
          scale: z.number().min(0.1).max(100).default(4).meta({
            description: "Saturation scale for throughput or hit rate.",
          }),
        })
      )
      .min(1)
      .max(4)
      .meta({ description: "One to four named curves." }),
    xMin: z
      .number()
      .min(1)
      .max(19)
      .default(1)
      .meta({ description: "Positive start of the domain." }),
    xMax: z
      .number()
      .min(2)
      .max(20)
      .default(10)
      .meta({ description: "Domain end, greater than start." }),
    scale: z
      .enum(["linear", "log"])
      .default("linear")
      .meta({ description: "Horizontal axis scale; vertical axis is linear." }),
    points: z
      .array(
        z.object({
          x: z
            .number()
            .min(1)
            .max(20)
            .meta({ description: "Marked argument within the domain." }),
          label: text("Marked point caption."),
        })
      )
      .min(0)
      .max(4)
      .default([])
      .meta({ description: "Annotated argument positions." }),
    samples: integer("Number of animation samples.", 10, 80).default(30),
    predictQuestions: questions,
  })
  .meta({ "x-grasp-constraints": constraints });
export type Params = z.output<typeof paramsSchema>;
