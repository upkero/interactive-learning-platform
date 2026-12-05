import { assertConstraints } from "../../core/constraints";
import type { Frame } from "../../core/types";
import { ask, finish } from "../shared/model";
import { paramsSchema, constraints, type Params } from "./schema";
export interface StateFrame extends Frame {
  current: string;
  transition?: number;
  error: boolean;
  event?: string;
}
export function buildFrames(input: Params): StateFrame[] {
  const p = paramsSchema.parse(input);
  assertConstraints(p, constraints);
  return buildValidatedFrames(p);
}

export function buildValidatedFrames(p: Params): StateFrame[] {
  let current = p.initial;
  const frames: StateFrame[] = [
    {
      current,
      error: false,
      captionKey: "state-machine.initial",
      captionVars: { state: current },
    },
  ];
  for (const [i, event] of p.events.entries()) {
    const index = p.transitions.findIndex(
      (e) => e.from === current && e.event === event
    );
    if (index < 0) {
      frames.push({
        current,
        error: true,
        event,
        captionKey: "state-machine.error",
        captionVars: { state: current, event },
      });
      break;
    }
    const next = p.transitions[index].to;
    frames.push({
      current,
      event,
      transition: index,
      error: false,
      captionKey: "state-machine.event",
      captionVars: { state: current, event },
      question: ask(
        `state-${i}`,
        "state-machine.question",
        p.states.map((s) => s.id),
        next
      ),
    });
    current = next;
    frames.push({
      current,
      transition: index,
      event,
      error: false,
      captionKey: "state-machine.transition",
      captionVars: { state: current, event },
    });
  }
  return finish(frames, p.predictQuestions);
}
