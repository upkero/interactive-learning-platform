import { expect, it } from "vitest";
import fc from "fast-check";
import { buildFrames } from "./frames";
import { paramsSchema } from "./schema";
for (const algorithm of ["fcfs", "sjf", "rr"] as const)
  it(`${algorithm}: conserves execution, respects arrivals and CPU exclusivity`, () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            arrival: fc.integer({ min: 0, max: 100 }),
            duration: fc.integer({ min: 1, max: 20 }),
          }),
          { minLength: 1, maxLength: 8 }
        ),
        fc.integer({ min: 1, max: 100 }),
        (items, quantum) => {
          const processes = items.map((v, i) => ({ ...v, id: `P${i}` }));
          const p = paramsSchema.parse({
              variant: "schedule",
              algorithm,
              processes,
              quantum,
              predictQuestions: 10,
            }),
            f = buildFrames(p),
            intervals = f[0].intervals;
          expect(f.length).toBeLessThanOrEqual(200);
          expect(buildFrames(p)).toEqual(f);
          for (const process of processes) {
            const own = intervals.filter((v) => v.lane === process.id);
            expect(own.reduce((n, v) => n + v.end - v.start, 0)).toBe(
              process.duration
            );
            expect(own.every((v) => v.start >= process.arrival)).toBe(true);
          }
          intervals.forEach((v, i) => {
            expect(v.end).toBeGreaterThan(v.start);
            if (i) expect(v.start).toBeGreaterThanOrEqual(intervals[i - 1].end);
            if (algorithm === "rr")
              expect(v.end - v.start).toBeLessThanOrEqual(quantum);
          });
          for (const [i, frame] of f.entries())
            if (frame.question) {
              const next = intervals.find(
                (v) => v.start <= f[i + 1].time && v.end > f[i + 1].time
              );
              expect(processes[Number(frame.question.correctId)].id).toBe(
                next!.lane
              );
            }
        }
      ),
      { numRuns: 100 }
    );
  });
it("uses deterministic FCFS/SJF ties and enqueues arrivals before RR requeue", () => {
  const processes = [
    { id: "A", arrival: 0, duration: 4 },
    { id: "B", arrival: 1, duration: 2 },
    { id: "C", arrival: 2, duration: 1 },
  ];
  const intervals = buildFrames(
    paramsSchema.parse({
      variant: "schedule",
      algorithm: "rr",
      quantum: 2,
      processes,
    })
  )[0].intervals;
  expect(intervals.map((i) => i.lane)).toEqual(["A", "B", "C", "A"]);
  expect(
    buildFrames(
      paramsSchema.parse({ variant: "schedule", algorithm: "sjf", processes })
    )[0].intervals.map((i) => i.lane)
  ).toEqual(["A", "C", "B"]);
});
it("retains concurrent explicit intervals; rejects malformed references and bounds", () => {
  const p = paramsSchema.parse({
    variant: "explicit",
    lanes: ["A", "B"],
    intervals: [
      { lane: "A", start: 0, end: 5, kind: "lock" },
      { lane: "B", start: 1, end: 3, kind: "run" },
    ],
  });
  expect(buildFrames(p)[0].intervals).toEqual(
    p.variant === "explicit" ? p.intervals : []
  );
  for (const patch of [
    { lanes: ["A", "A"] },
    { intervals: [{ lane: "X", start: 0, end: 1, kind: "run" }] },
    { intervals: [{ lane: "A", start: 4, end: 1, kind: "run" }] },
  ])
    expect(() => buildFrames(paramsSchema.parse({ ...p, ...patch }))).toThrow();
  expect(() =>
    buildFrames(
      paramsSchema.parse({
        variant: "schedule",
        algorithm: "rr",
        processes: [
          { id: "A", arrival: 0, duration: 1 },
          { id: "A", arrival: 1, duration: 1 },
        ],
      })
    )
  ).toThrow();
});
