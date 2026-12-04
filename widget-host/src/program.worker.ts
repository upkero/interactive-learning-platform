import {
  createWidgetProgram,
  type WidgetCommand,
  type WidgetEvent,
  type WidgetFrameModel,
  type WidgetProgramEngine,
} from "@grasp/primitives/widget-program";

type Inputs = Parameters<WidgetProgramEngine["update"]>[0];

export type ProgramRequest =
  | { type: "init"; program: string; inputs: Inputs }
  | { type: "update"; inputs: Inputs }
  | { type: "dispatch"; command: WidgetCommand };
type ProgramJob = ProgramRequest & { id: number };

export type ProgramResult =
  | { id: number; model: WidgetFrameModel; events: WidgetEvent[] }
  | { id: number; error: string };

let engine: WidgetProgramEngine | undefined;

self.addEventListener("message", ({ data: job }: MessageEvent<ProgramJob>) => {
  try {
    if (job.type === "init") engine = createWidgetProgram(job.program);
    if (!engine) throw new Error("Missing widget program");
    if (job.type === "dispatch") {
      self.postMessage({ id: job.id, ...engine.dispatch(job.command) } satisfies ProgramResult);
    } else {
      self.postMessage({ id: job.id, model: engine.update(job.inputs), events: [] } satisfies ProgramResult);
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : "Widget program failed";
    self.postMessage({ id: job.id, error: message } satisfies ProgramResult);
  }
});
