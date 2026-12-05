import { definePrimitive } from "../../core/definePrimitive";
import { createStepPrimitive } from "../../core/createStepPrimitive";
import { paramsSchema } from "./schema";
import { buildValidatedFrames } from "./frames";
import { Scene } from "./Scene";
const modes = ["watch", "steps", "predict"] as const;
export const laneTimeline = definePrimitive({
  id: "lane-timeline",
  version: "1.0.0",
  title: "Lane timeline",
  description:
    "Single-CPU FCFS, non-preemptive SJF or Round Robin with explicit arrivals, or supplied run/wait/lock intervals for concurrent transactions. Equal scheduling priorities use input order. Not multicore scheduling or a database simulator.",
  paramsSchema,
  modes,
  labelKeys: [
    "lane-timeline.run",
    "lane-timeline.wait",
    "lane-timeline.lock",
    "lane-timeline.caption",
    "lane-timeline.question",
    "lane-timeline.readQuestion",
    "lane-timeline.policy.fcfs",
    "lane-timeline.policy.sjf",
    "lane-timeline.policy.rr",
    "lane-timeline.processInput",
    "primitive.option",
    "primitive.explanation",
  ],
  examples: [
    {
      name: "fcfs",
      intent: "Show first-come first-served scheduling.",
      mode: "watch",
      params: {
        variant: "schedule",
        algorithm: "fcfs",
        processes: [
          { id: "P1", arrival: 0, duration: 4 },
          { id: "P2", arrival: 1, duration: 2 },
        ],
      },
    },
    {
      name: "sjf",
      intent: "Compare shortest-job-first after simultaneous arrivals.",
      mode: "steps",
      params: {
        variant: "schedule",
        algorithm: "sjf",
        processes: [
          { id: "P1", arrival: 0, duration: 6 },
          { id: "P2", arrival: 0, duration: 2 },
        ],
      },
    },
    {
      name: "round-robin",
      intent: "Predict the next process under round robin with quantum 2.",
      mode: "predict",
      params: {
        variant: "schedule",
        algorithm: "rr",
        quantum: 2,
        processes: [
          { id: "P1", arrival: 0, duration: 5 },
          { id: "P2", arrival: 1, duration: 3 },
        ],
      },
    },
    {
      name: "transactions",
      intent: "Show concurrent transactions waiting on a lock.",
      mode: "predict",
      params: {
        variant: "explicit",
        lanes: ["T1", "T2"],
        intervals: [
          { lane: "T1", start: 0, end: 3, kind: "lock" },
          { lane: "T2", start: 1, end: 3, kind: "wait" },
          { lane: "T2", start: 3, end: 5, kind: "run" },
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
