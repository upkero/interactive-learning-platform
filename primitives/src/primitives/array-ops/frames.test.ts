import { expect, it } from "vitest";
import fc from "fast-check";
import { buildFrames } from "./frames";
import { paramsSchema } from "./schema";
const values = fc.array(fc.integer({ min: -50, max: 50 }), {
  minLength: 1,
  maxLength: 12,
});
it("sorts every input, conserves cell identity and predicts actual swaps", () => {
  fc.assert(
    fc.property(
      values,
      fc.constantFrom("bubble", "insertion", "selection"),
      (input, operation) => {
        const p = paramsSchema.parse({
          operation,
          values: input,
          predictQuestions: 10,
        });
        const f = buildFrames(p);
        const byId = new Map(input.map((v, i) => [`cell-${i}`, v]));
        expect(f.length).toBeLessThanOrEqual(200);
        expect(buildFrames(p)).toEqual(f);
        expect(f.at(-1)!.cells.map((c) => c.value)).toEqual(
          [...input].sort((a, b) => a - b)
        );
        for (const [i, frame] of f.entries()) {
          expect(frame.cells.map((c) => c.value).sort((a, b) => a - b)).toEqual(
            [...input].sort((a, b) => a - b)
          );
          for (const cell of frame.cells)
            expect(cell.value).toBe(byId.get(cell.id));
          expect(frame.cells.map((c) => c.id).sort()).toEqual(
            input.map((_, j) => `cell-${j}`).sort()
          );
          if (frame.question) {
            const [a, b] = frame.active;
            const yes =
              operation === "selection"
                ? frame.cells[b].value < frame.cells[a].value
                : frame.cells[a].value > frame.cells[b].value;
            expect(frame.question.correctId).toBe(yes ? "yes" : "no");
            if (operation !== "selection") {
              const expected = [...frame.cells];
              if (yes) {
                [expected[a], expected[b]] = [expected[b], expected[a]];
                expect(f[i + 1].captionKey).toBe("array-ops.swap");
              } else expect(f[i + 1].captionKey).not.toBe("array-ops.swap");
              expect(f[i + 1].cells).toEqual(expected);
            }
          }
        }
        expect(input).toEqual(p.values);
      }
    ),
    { numRuns: 200 }
  );
});
it("binary search returns exactly an existing target and sorts a copy", () => {
  fc.assert(
    fc.property(values, fc.integer({ min: -60, max: 60 }), (input, target) => {
      const p = paramsSchema.parse({
        operation: "binary-search",
        values: input,
        target,
        predictQuestions: 10,
      });
      const f = buildFrames(p),
        last = f.at(-1)!;
      expect(f.every((frame) => frame.target === target)).toBe(true);
      expect(last.found !== undefined).toBe(input.includes(target));
      if (last.found !== undefined)
        expect(last.cells[last.found].value).toBe(target);
      for (const frame of f)
        if (frame.question) {
          const v = frame.cells[frame.active[0]].value;
          expect(frame.question.correctId).toBe(
            v === target ? "2" : v < target ? "1" : "0"
          );
        }
      expect(f[0].cells.map((c) => c.value)).toEqual(input);
    }),
    { numRuns: 150 }
  );
});
it("handles reverse maximum arrays and rejects bounds", () => {
  for (const operation of ["bubble", "insertion", "selection"] as const)
    expect(
      buildFrames(
        paramsSchema.parse({
          operation,
          values: Array.from({ length: 12 }, (_, i) => 12 - i),
        })
      ).length
    ).toBeLessThanOrEqual(200);
  expect(
    paramsSchema.safeParse({ operation: "bubble", values: Array(13).fill(1) })
      .success
  ).toBe(false);
  expect(
    paramsSchema.safeParse({
      operation: "binary-search",
      values: Array(16).fill(1),
      target: 1,
    }).success
  ).toBe(true);
});
