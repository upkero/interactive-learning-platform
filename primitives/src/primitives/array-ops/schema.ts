import { z } from "zod";
import { value, questions } from "../shared/model";
const values = (max: number) =>
  z.array(value()).min(1).max(max).meta({
    description:
      "Input integer array. Sorting is stable by identity except selection sort.",
  });
export const paramsSchema = z.discriminatedUnion("operation", [
  z.object({
    operation: z
      .enum(["bubble", "insertion", "selection"])
      .meta({ description: "Sorting algorithm." }),
    values: values(12),
    predictQuestions: questions,
  }),
  z.object({
    operation: z
      .literal("binary-search")
      .meta({ description: "Binary search on a sorted copy of the input." }),
    values: values(16),
    target: value().meta({ description: "Value to find." }),
    predictQuestions: questions,
  }),
]);
export type Params = z.output<typeof paramsSchema>;
