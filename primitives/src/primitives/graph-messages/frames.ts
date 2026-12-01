import {
  forceSimulation,
  forceManyBody,
  forceLink,
  forceCenter,
  type SimulationNodeDatum,
} from "d3-force";
import type { Frame } from "../../core/types";
import { ask, binary, finish, unique } from "../shared/model";
import { paramsSchema, type Params } from "./schema";
export interface GraphFrame extends Frame {
  nodes: { id: string; x: number; y: number; label: string }[];
  message?: Params["messages"][number];
  stage: "initial" | "sending" | "delivered" | "lost";
}
export function buildFrames(input: Params): GraphFrame[] {
  const p = paramsSchema.parse(input);
  unique(p.nodes.map((n) => n.id));
  const ids = new Set(p.nodes.map((n) => n.id));
  for (const e of [...p.edges, ...p.messages])
    if (!ids.has(e.from) || !ids.has(e.to) || e.from === e.to)
      throw new Error("Invalid graph endpoint.");
  for (const m of p.messages)
    if (
      !p.edges.some(
        (e) =>
          (e.from === m.from && e.to === m.to) ||
          (e.to === m.from && e.from === m.to)
      )
    )
      throw new Error("Message needs a link.");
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
    const question =
      i % 2 === 0
        ? binary(`delivery-${i}`, "graph-messages.deliveryQuestion", !m.lost)
        : ask(
            `receiver-${i}`,
            "graph-messages.receiverQuestion",
            p.nodes.map((n) => n.id),
            m.to
          );
    frames.push({
      nodes: positioned,
      message: m,
      stage: "sending",
      captionKey: "graph-messages.sending",
      captionVars: {
        from: m.from,
        to: m.to,
        message: m.label,
        loss: m.lost ? "×" : "✓",
      },
      question,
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
