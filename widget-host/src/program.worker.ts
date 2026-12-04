import {
  createWidgetProgram,
  MAX_MESSAGE_BYTES,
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
    if (job.type !== "dispatch" && new TextEncoder().encode(JSON.stringify(job.inputs)).byteLength > MAX_MESSAGE_BYTES) {
      throw new Error("Widget inputs exceed the message limit");
    }
    if (job.type === "init") engine = createWidgetProgram(job.program);
    if (!engine) throw new Error("Missing widget program");
    const payload = job.type === "dispatch"
      ? engine.dispatch(job.command)
      : { model: engine.update(job.inputs), events: [] };
    const result = { id: job.id, ...payload } satisfies ProgramResult;
    if (new TextEncoder().encode(JSON.stringify(result)).byteLength > MAX_MESSAGE_BYTES) {
      throw new Error("Widget output exceeds the message limit");
    }
    self.postMessage(result);
  } catch (error) {
    const message = error instanceof Error ? error.message : "Widget program failed";
    self.postMessage({ id: job.id, error: message } satisfies ProgramResult);
  }
});
