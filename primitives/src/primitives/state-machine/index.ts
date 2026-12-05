import { definePrimitive } from "../../core/definePrimitive";
import { createStepPrimitive } from "../../core/createStepPrimitive";
import { paramsSchema } from "./schema";
import { buildValidatedFrames } from "./frames";
import { Scene } from "./Scene";
const modes = ["watch", "steps", "predict"] as const;
export const stateMachine = definePrimitive({
  id: "state-machine",
  version: "1.0.0",
  title: "Finite state machine",
  description:
    "State transitions of a single protocol endpoint (for example the TCP lifecycle) or operating-system process. A deterministic automaton with up to twelve named states and explicit events; stops on missing transitions. Circular or layered layout. For transmissions between participants use graph-messages; not for probabilistic or nondeterministic transitions.",
  paramsSchema,
  modes,
  labelKeys: [
    "state-machine.initial",
    "state-machine.event",
    "state-machine.transition",
    "state-machine.error",
    "state-machine.question",
    "state-machine.states",
    "state-machine.events",
    "state-machine.route",
    "primitive.option",
    "primitive.explanation",
  ],
  examples: [
    {
      name: "tcp-lifecycle",
      intent:
        "Show the state transitions of one TCP endpoint: CLOSED -> SYN-SENT -> ESTABLISHED -> FIN-WAIT -> CLOSED, triggered by open, SYN-ACK, close and ACK. Highlight the current state and the transition taken for each event.",
      mode: "watch",
      params: {
        states: [
          { id: "CLOSED", label: "CLOSED" },
          { id: "SYN-SENT", label: "SYN-SENT" },
          { id: "ESTABLISHED", label: "ESTABLISHED" },
          { id: "FIN-WAIT", label: "FIN-WAIT" },
        ],
        transitions: [
          { from: "CLOSED", to: "SYN-SENT", event: "open" },
          { from: "SYN-SENT", to: "ESTABLISHED", event: "SYN-ACK" },
          { from: "ESTABLISHED", to: "FIN-WAIT", event: "close" },
          { from: "FIN-WAIT", to: "CLOSED", event: "ACK" },
        ],
        initial: "CLOSED",
        events: ["open", "SYN-ACK", "close", "ACK"],
      },
    },
    {
      name: "process-states",
      intent: "Explain ready, running and blocked process states.",
      mode: "steps",
      params: {
        states: [
          { id: "ready", label: "ready" },
          { id: "running", label: "running" },
          { id: "blocked", label: "blocked" },
        ],
        transitions: [
          { from: "ready", to: "running", event: "dispatch" },
          { from: "running", to: "blocked", event: "io" },
          { from: "blocked", to: "ready", event: "done" },
        ],
        initial: "ready",
        events: ["dispatch", "io", "done"],
        layout: "layers",
      },
    },
    {
      name: "invalid-event",
      intent: "Demonstrate an event not permitted by an automaton.",
      mode: "predict",
      params: {
        states: [
          { id: "off", label: "off" },
          { id: "on", label: "on" },
        ],
        transitions: [{ from: "off", to: "on", event: "start" }],
        initial: "off",
        events: ["start", "start"],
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
