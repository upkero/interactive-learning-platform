import { expect, it } from "vitest";
import fc from "fast-check";
import { buildFrames, evaluate } from "./frames";
import { paramsSchema } from "./schema";
it("computes the whitelisted functions and handles equal maxima", () => {
  const cases = {
    linear: 2,
    "n-log-n": 2,
    quadratic: 4,
    exponential: 4,
    throughput: 1 / 3,
    "hit-rate": 1 - Math.exp(-0.5),
  } as const;
  for (const [fn, expected] of Object.entries(cases)) {
    const p = paramsSchema.parse({
      curves: [{ id: "a", label: "A", function: fn }],
    });
    expect(evaluate(p.curves[0], 2)).toBeCloseTo(expected);
  }
  const f = buildFrames(
    paramsSchema.parse({
      curves: [
        { id: "a", label: "A", function: "linear" },
        { id: "b", label: "B", function: "linear" },
      ],
      predictQuestions: 10,
    })
  );
  expect(f.every((v) => v.winner === "__equal__")).toBe(true);
  expect(f.find((v) => v.question)!.question!.correctId).toBe("2");
});
it("samples linear/log domains deterministically with correct questions", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("linear", "log"),
      fc.integer({ min: 10, max: 80 }),
      fc.constantFrom(
        "linear",
        "n-log-n",
        "quadratic",
        "exponential",
        "throughput",
        "hit-rate"
      ),
      (scale, samples, fn) => {
        const p = paramsSchema.parse({
          scale,
          samples,
          curves: [
            { id: "a", label: "A", function: fn },
            { id: "b", label: "B", function: "linear", factor: 2 },
          ],
          points: [{ x: 2, label: "two" }],
          predictQuestions: 10,
        });
        const f = buildFrames(p);
        expect(buildFrames(p)).toEqual(f);
        expect(f[0].x).toBeCloseTo(p.xMin);
        expect(f.at(-1)!.x).toBeCloseTo(p.xMax);
        expect(f.length).toBe(samples + 1);
        for (const frame of f) {
          expect(frame.values.every((v) => Number.isFinite(v.value))).toBe(
            true
          );
          if (frame.question) {
            const max = Math.max(...frame.values.map((v) => v.value));
            const leaders = frame.values.filter(
              (v) =>
                Math.abs(v.value - max) <= 1e-9 * Math.max(1, Math.abs(max))
            );
            expect(frame.question.correctId).toBe(
              leaders.length > 1
                ? "2"
                : String(frame.values.findIndex((v) => v.id === leaders[0].id))
            );
          }
        }
      }
    ),
    { numRuns: 100 }
  );
});
it("one curve has no prediction; rejects invalid domains, ids and formulas", () => {
  const base = { curves: [{ id: "a", label: "A", function: "linear" }] };
  expect(buildFrames(paramsSchema.parse(base)).every((f) => !f.question)).toBe(
    true
  );
  for (const patch of [
    { xMin: 10, xMax: 3 },
    { points: [{ x: 20, label: "outside" }] },
    { curves: [base.curves[0], base.curves[0]] },
    { curves: [{ ...base.curves[0], id: "__equal__" }] },
  ])
    expect(() =>
      buildFrames(paramsSchema.parse({ ...base, ...patch }))
    ).toThrow();
  expect(
    paramsSchema.safeParse({
      curves: [{ ...base.curves[0], function: "eval(x)" }],
    }).success
  ).toBe(false);
});
