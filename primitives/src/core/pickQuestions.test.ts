import { expect, it } from "vitest";
import { pickQuestions } from "./pickQuestions";
const frames = Array.from({ length: 10 }, (_, i) => ({
  captionKey: String(i),
  question: { id: String(i), promptKey: "p", options: [], correctId: "x" },
}));
it("selects evenly without mutation, supports zero and excess counts", () => {
  expect(
    pickQuestions(frames, 3)
      .filter((f) => f.question)
      .map((f) => f.captionKey)
  ).toEqual(["1", "5", "8"]);
  expect(pickQuestions(frames, 0).some((f) => f.question)).toBe(false);
  expect(pickQuestions(frames, 20)).toEqual(frames);
  expect(frames.every((f) => f.question)).toBe(true);
  expect(pickQuestions([], 3)).toEqual([]);
  for (const n of [-1, 0.5, NaN])
    expect(() => pickQuestions(frames, n)).toThrow();
});
