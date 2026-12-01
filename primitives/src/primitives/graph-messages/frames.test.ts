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
            id: String(i),
            label: String(i),
          })),
          edges = nodes
            .slice(1)
            .map((_, i) => ({ from: String(i), to: String(i + 1) }));
        const messages = losses.map((lost, i) => ({
          from: String(i % (n - 1)),
          to: String((i % (n - 1)) + 1),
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
          const q = f[1 + i * 2].question;
          if (q) expect(q.correctId).toBe(i % 2 ? m.to : m.lost ? "no" : "yes");
        });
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
