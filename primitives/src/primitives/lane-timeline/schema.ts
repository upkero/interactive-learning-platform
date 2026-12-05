import { z } from "zod";
import type { Constraints } from "../../core/constraints";
import { text, integer, questions } from "../shared/model";
const time = (desc: string, min = 0) => integer(desc, min, 100);
export const constraints: Constraints = {
  version: 1,
  rules: [
    {
      kind: "unique",
      array: "processes",
      fields: ["id"],
      when: { field: "variant", equals: "schedule" },
    },
    {
      kind: "unique",
      array: "lanes",
      when: { field: "variant", equals: "explicit" },
    },
    {
      kind: "references",
      array: "intervals",
      fields: ["lane"],
      target: "lanes",
      when: { field: "variant", equals: "explicit" },
    },
    {
      kind: "less",
      array: "intervals",
      lower: "start",
      upper: "end",
      when: { field: "variant", equals: "explicit" },
    },
  ],
};
export const paramsSchema = z
  .discriminatedUnion("variant", [
    z.object({
      variant: z.literal("schedule").meta({
        description: "Single-CPU non-preemptive FCFS/SJF or round robin.",
      }),
      processes: z
        .array(
          z.object({
            id: text("Unique process id."),
            arrival: time("Arrival time."),
            duration: integer(
              "Required CPU time; bound guarantees every dispatch fits the frame budget.",
              1,
              20
            ),
          })
        )
        .min(1)
        .max(8)
        .meta({ description: "Processes; ties retain input order." }),
      algorithm: z
        .enum(["fcfs", "sjf", "rr"])
        .meta({ description: "Scheduling policy; SJF is non-preemptive." }),
      quantum: integer("Positive round-robin quantum.", 1, 100).default(2),
      predictQuestions: questions,
    }),
    z.object({
      variant: z.literal("explicit").meta({
        description: "Explicit intervals including concurrent transactions.",
      }),
      lanes: z
        .array(text("Unique lane id."))
        .min(1)
        .max(8)
        .meta({ description: "Lane order." }),
      intervals: z
        .array(
          z.object({
            lane: text("Existing lane id."),
            start: integer("Start time.", 0, 1000),
            end: integer("End time, greater than start.", 1, 1000),
            kind: z
              .enum(["run", "wait", "lock"])
              .meta({ description: "Interval type." }),
          })
        )
        .min(1)
        .max(60)
        .meta({ description: "Intervals; concurrency is allowed." }),
      predictQuestions: questions,
    }),
  ])
  .meta({ "x-grasp-constraints": constraints });
export type Params = z.output<typeof paramsSchema>;
export interface Interval {
  lane: string;
  start: number;
  end: number;
  kind: "run" | "wait" | "lock";
}
