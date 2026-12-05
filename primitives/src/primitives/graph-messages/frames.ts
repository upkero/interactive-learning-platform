import { assertConstraints } from "../../core/constraints";
import {
  forceSimulation,
  forceManyBody,
  forceLink,
  forceCenter,
  type SimulationNodeDatum,
} from "d3-force";
import type { Frame } from "../../core/types";
import { binary, finish } from "../shared/model";
import { paramsSchema, constraints, type Params } from "./schema";
export interface GraphFrame extends Frame {
  nodes: { id: string; x: number; y: number; label: string }[];
  message?: Params["messages"][number];
  stage: "initial" | "sending" | "delivered" | "lost";
}
export function buildFrames(input: Params): GraphFrame[] {
  const p = paramsSchema.parse(input);
  assertConstraints(p, constraints);
  return buildValidatedFrames(p);
}

export function buildValidatedFrames(p: Params): GraphFrame[] {
  const nodes: (SimulationNodeDatum & { id: string; label: string })[] =
    p.nodes.map((n, i) => ({
      ...n,
      x: 250 + 150 * Math.cos((i * 2 * Math.PI) / p.nodes.length),
      y: 180 + 100 * Math.sin((i * 2 * Math.PI) / p.nodes.length),
    }));
  if (nodes.length === 2) {
    nodes[0].x = 100;
    nodes[0].y = 120;
    nodes[1].x = 400;
    nodes[1].y = 120;
  } else {
    const simulation = forceSimulation(nodes)
      .stop()
      .force("charge", forceManyBody().strength(-250))
      .force("center", forceCenter(250, 160))
      .force(
        "link",
        forceLink(p.edges.map((e) => ({ source: e.from, target: e.to })))
          .id((n) => (n as { id: string }).id)
          .distance(130)
      );
    simulation.tick(160);
    simulation.stop();
  }
  const positioned = nodes.map((n) => ({
    id: n.id,
    label: n.label,
    x: Math.max(75, Math.min(425, n.x!)),
    y: Math.max(60, Math.min(260, n.y!)),
  }));
  const frames: GraphFrame[] = [
    {
      nodes: positioned,
      stage: "initial",
      captionKey: "graph-messages.initial",
    },
  ];
  for (const [i, m] of p.messages.entries()) {
    frames.push({
      nodes: positioned,
      message: m,
      stage: "sending",
      captionKey:
        m.channelState === "open"
          ? "graph-messages.sending-open"
          : m.channelState === "blocked"
            ? "graph-messages.sending-blocked"
            : "graph-messages.sending",
      captionVars: {
        from: m.from,
        to: m.to,
        message: m.label,
      },
      question: m.channelState
        ? binary(
            `delivery-${i}`,
            "graph-messages.deliveryQuestion",
            m.channelState === "open"
          )
        : undefined,
    });
    frames.push({
      nodes: positioned,
      message: m,
      stage: m.lost ? "lost" : "delivered",
      captionKey: m.lost ? "graph-messages.lost" : "graph-messages.delivered",
      captionVars: { message: m.label, to: m.to },
    });
  }
  return finish(frames, p.predictQuestions);
}
