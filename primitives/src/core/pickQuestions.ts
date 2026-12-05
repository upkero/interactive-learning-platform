import type { Frame } from "./types";

/** Retain evenly spaced questions; never mutate the original sequence. */
export function pickQuestions<F extends Frame>(
  frames: readonly F[],
  count: number
): F[] {
  if (!Number.isInteger(count) || count < 0)
    throw new Error("Question count must be a non-negative integer.");
  const indices = frames.flatMap((f, i) => (f.question ? [i] : []));
  const selected = new Set<number>();
  const n = Math.min(count, indices.length);
  for (let i = 0; i < n; i++)
    selected.add(indices[Math.floor(((i + 0.5) * indices.length) / n)]);
  return frames.map((frame, i) => {
    if (!frame.question || selected.has(i)) return { ...frame };
    const { question: _question, ...rest } = frame;
    return rest as F;
  });
}
