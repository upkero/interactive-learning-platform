import { expect, it } from "vitest";
import fc from "fast-check";
import { buildFrames } from "./frames";
import { paramsSchema } from "./schema";
const base = {
  states: [
    { id: "a", label: "A" },
    { id: "b", label: "B" },
  ],
  transitions: [
    { from: "a", to: "b", event: "next" },
    { from: "b", to: "a", event: "next" },
  ],
  initial: "a",
};
it("applies a sequence exactly and stops at first invalid event", () => {
  fc.assert(
    fc.property(
      fc.array(fc.constantFrom("next", "bad"), { minLength: 1, maxLength: 40 }),
      (events) => {
        const p = paramsSchema.parse({ ...base, events, predictQuestions: 10 }),
          f = buildFrames(p);
        expect(f).toEqual(buildFrames(p));
        let current = "a",
          error = false;
        for (const event of events) {
          if (event === "bad") {
            error = true;
            break;
          }
          current = current === "a" ? "b" : "a";
        }
        expect(f.at(-1)!.current).toBe(current);
        expect(f.at(-1)!.error).toBe(error);
        for (const [i, frame] of f.entries())
          if (frame.question)
            expect(base.states[Number(frame.question.correctId)].id).toBe(
              f[i + 1].current
            );
      }
    ),
    { numRuns: 100 }
  );
});
it("rejects ambiguous/unknown states and supports self transitions", () => {
  for (const patch of [
    { initial: "x" },
    { states: [base.states[0], base.states[0]] },
    { transitions: [{ from: "a", to: "x", event: "next" }] },
    { transitions: [...base.transitions, base.transitions[0]] },
  ])
    expect(() =>
      buildFrames(paramsSchema.parse({ ...base, events: ["next"], ...patch }))
    ).toThrow();
  expect(
    buildFrames(
      paramsSchema.parse({
        ...base,
        transitions: [{ from: "a", to: "a", event: "next" }],
        events: ["next"],
      })
    ).at(-1)!.current
  ).toBe("a");
});
