import { expect, it } from "vitest";
import fc from "fast-check";
import { buildFrames } from "./frames";
import { paramsSchema } from "./schema";
it("preserves every transmission, loss and deterministic layout at all supported sizes", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 2, max: 8 }),
      fc.array(fc.boolean(), { minLength: 1, maxLength: 20 }),
      (n, losses) => {
        const nodes = Array.from({ length: n }, (_, i) => ({
            id: `participant-${i * 7}`,
            label: String(i),
          })),
          edges = nodes
            .slice(1)
            .map((_, i) => ({ from: nodes[i].id, to: nodes[i + 1].id }));
        const messages = losses.map((lost, i) => ({
          from: nodes[i % (n - 1)].id,
          to: nodes[(i % (n - 1)) + 1].id,
          label: "data",
          lost,
        }));
        const p = paramsSchema.parse({
            nodes,
            edges,
            messages,
            predictQuestions: 10,
          }),
          f = buildFrames(p);
        expect(f).toEqual(buildFrames(p));
        expect(f.length).toBe(1 + messages.length * 2);
        messages.forEach((m, i) => {
          expect(f[2 + i * 2].stage).toBe(m.lost ? "lost" : "delivered");
          expect(f[1 + i * 2].question).toBeUndefined();
          expect(f[1 + i * 2].captionVars).not.toHaveProperty("loss");
          expect(f[2 + i * 2].question).toBeUndefined();
        });
        expect(f.filter((v) => v.question)).toHaveLength(0);
        for (const node of f[0].nodes)
          expect(Number.isFinite(node.x) && Number.isFinite(node.y)).toBe(true);
      }
    ),
    { numRuns: 70 }
  );
});
it("rejects duplicate nodes, missing endpoints, self links and absent channels", () => {
  const good = {
    nodes: [
      { id: "a", label: "A" },
      { id: "b", label: "B" },
    ],
    edges: [{ from: "a", to: "b" }],
    messages: [{ from: "a", to: "b", label: "X" }],
  };
  for (const patch of [
    { nodes: [good.nodes[0], good.nodes[0]] },
    { edges: [{ from: "a", to: "x" }] },
    { edges: [{ from: "a", to: "a" }] },
    {
      nodes: [...good.nodes, { id: "c", label: "C" }],
      messages: [{ from: "a", to: "c", label: "X" }],
    },
  ])
    expect(() =>
      buildFrames(paramsSchema.parse({ ...good, ...patch }))
    ).toThrow();
});
it("asks delivery only when a public channel condition determines it", () => {
  for (const channelState of ["open", "blocked"] as const) {
    const f = buildFrames(
      paramsSchema.parse({
        nodes: [
          { id: "a", label: "A" },
          { id: "b", label: "B" },
        ],
        edges: [{ from: "a", to: "b" }],
        messages: [
          {
            from: "a",
            to: "b",
            label: "DATA",
            channelState,
            lost: channelState === "blocked",
          },
        ],
      })
    );
    expect(f[1].captionKey).toBe(`graph-messages.sending-${channelState}`);
    expect(f[1].captionVars).not.toHaveProperty("loss");
    expect(f[1].question!.correctId).toBe(
      channelState === "open" ? "yes" : "no"
    );
    expect(f[2].stage).toBe(channelState === "open" ? "delivered" : "lost");
  }
});
it("does not turn a hidden suffix into a sender/retry question", () => {
  for (const lost of [false, true]) {
    const base = {
      nodes: [
        { id: "a", label: "A" },
        { id: "b", label: "B" },
      ],
      edges: [{ from: "a", to: "b" }],
    };
    const prefix = { from: "a", to: "b", label: "DATA", lost };
    const same = buildFrames(
      paramsSchema.parse({
        ...base,
        messages: [prefix, { from: "a", to: "b", label: "retry" }],
      })
    );
    const other = buildFrames(
      paramsSchema.parse({
        ...base,
        messages: [prefix, { from: "b", to: "a", label: "anything" }],
      })
    );
    expect(same.slice(0, 3)).toEqual(other.slice(0, 3));
    expect(same.every((f) => !f.question)).toBe(true);
    expect(other.every((f) => !f.question)).toBe(true);
  }
});

it("selects question positions globally while each retained answer depends only on the visible frame", () => {
  const base = {
    nodes: [
      { id: "a", label: "A" },
      { id: "b", label: "B" },
    ],
    edges: [{ from: "a", to: "b" }],
  };
  for (const limit of [1, 2]) {
    const first = {
      from: "a",
      to: "b",
      label: "DATA",
      channelState: "open" as const,
    };
    const suffix = { from: "b", to: "a", label: "OTHER" };
    const original = buildFrames(
      paramsSchema.parse({
        ...base,
        predictQuestions: limit,
        messages: [first, suffix],
      })
    );
    const extended = buildFrames(
      paramsSchema.parse({
        ...base,
        predictQuestions: limit,
        messages: [first, { ...suffix, channelState: "open" }],
      })
    );
    expect(original[1].question).toBeDefined();
    if (limit === 1) {
      expect(extended[1].question).toBeUndefined();
      expect(extended[3].question).toBeDefined();
    } else {
      expect(extended[1].question).toEqual(original[1].question);
    }
  }
});
