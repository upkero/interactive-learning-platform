import { definePrimitive } from "../../core/definePrimitive";
import { createStepPrimitive } from "../../core/createStepPrimitive";
import { paramsSchema } from "./schema";
import { buildValidatedFrames } from "./frames";
import { Scene } from "./Scene";
const modes = ["watch", "steps", "predict"] as const;
export const graphMessages = definePrimitive({
  id: "graph-messages",
  version: "1.0.0",
  title: "Network messages",
  description:
    "Ordered transmissions, delivery, loss and explicit retries between up to eight participants. Two-column view for two peers and deterministic force geometry otherwise. Illustrates TCP message exchanges and routing between participants. For state transitions within one endpoint use state-machine; does not simulate a complete network stack. Prediction questions require an explicit visible channelState; unannotated schedules are visualized without guessing future messages.",
  paramsSchema,
  modes,
  labelKeys: [
    "graph-messages.initial",
    "graph-messages.participants",
    "graph-messages.sending-open",
    "graph-messages.sending-blocked",
    "graph-messages.deliveryQuestion",
    "graph-messages.sending",
    "graph-messages.lost",
    "graph-messages.delivered",
    "primitive.option",
    "primitive.explanation",
  ],
  examples: [
    {
      name: "tcp-handshake",
      intent: "Show the TCP three-way handshake.",
      mode: "watch",
      params: {
        nodes: [
          { id: "C", label: "Client", role: "client" },
          { id: "S", label: "Server", role: "server" },
        ],
        edges: [{ from: "C", to: "S" }],
        messages: [
          { from: "C", to: "S", label: "SYN", channelState: "open" },
          { from: "S", to: "C", label: "SYN-ACK", channelState: "open" },
          { from: "C", to: "S", label: "ACK", channelState: "open" },
        ],
      },
    },
    {
      name: "lost-retry",
      intent: "Show a lost segment followed by an explicit retry.",
      mode: "predict",
      params: {
        nodes: [
          { id: "A", label: "Sender" },
          { id: "B", label: "Receiver" },
        ],
        edges: [{ from: "A", to: "B" }],
        messages: [
          {
            from: "A",
            to: "B",
            label: "DATA",
            lost: true,
            channelState: "blocked",
          },
          { from: "A", to: "B", label: "DATA retry", channelState: "open" },
        ],
      },
    },
    {
      name: "three-routers",
      intent: "Explain delivery through three routers.",
      mode: "steps",
      params: {
        nodes: [
          { id: "R1", label: "R1", role: "router" },
          { id: "R2", label: "R2", role: "router" },
          { id: "R3", label: "R3", role: "router" },
          { id: "C", label: "Client" },
          { id: "S", label: "Server" },
        ],
        edges: [
          { from: "C", to: "R1" },
          { from: "R1", to: "R2" },
          { from: "R2", to: "R3" },
          { from: "R3", to: "S" },
        ],
        messages: [
          { from: "C", to: "R1", label: "DATA", channelState: "open" },
          { from: "R1", to: "R2", label: "DATA", channelState: "open" },
          { from: "R2", to: "R3", label: "DATA", channelState: "open" },
          { from: "R3", to: "S", label: "DATA", channelState: "open" },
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
