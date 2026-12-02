import { z } from "zod";
import { MAX_FRAMES, type Frame, type PredictQuestion } from "../../core/types";
import { pickQuestions } from "../../core/pickQuestions";

export const text = (description: string) =>
  // Count Unicode code points in both JS and JSON Schema/Python, rather than
  // JS UTF-16 code units (which would reject server-accepted astral text on the client).
  z
    .string()
    .min(1)
    .regex(/^[\s\S]{1,32}(?![\s\S])/u)
    .meta({ description, maxLength: 32 });
export const integer = (description: string, min: number, max: number) =>
  z.number().int().min(min).max(max).meta({ description });
export const questions = integer(
  "Maximum evenly spaced prediction questions.",
  0,
  10
).default(3);
export const value = () => integer("Integer value.", -999, 999);
export function finish<F extends Frame>(frames: F[], n: number): F[] {
  if (!frames.length || frames.length > MAX_FRAMES)
    throw new Error("Frame budget exceeded.");
  return pickQuestions(frames, n);
}
export function unique(ids: readonly (string | number)[]) {
  if (new Set(ids).size !== ids.length)
    throw new Error("Identifiers must be unique.");
}
export function ask(
  id: string,
  promptKey: string,
  options: readonly string[],
  correct: string,
  promptVars?: Record<string, string | number>
): PredictQuestion {
  if (
    options.length < 2 ||
    new Set(options).size !== options.length ||
    !options.includes(correct)
  )
    throw new Error("Invalid question options.");
  return {
    id,
    promptKey,
    promptVars,
    options: options.map((v, i) => ({
      id: String(i),
      labelKey: "primitive.option",
      labelVars: { value: v },
    })),
    correctId: String(options.indexOf(correct)),
    explanationKey: "primitive.explanation",
  };
}
export function binary(id: string, key: string, yes: boolean): PredictQuestion {
  return {
    id,
    promptKey: key,
    options: [
      { id: "yes", labelKey: "common.yes" },
      { id: "no", labelKey: "common.no" },
    ],
    correctId: yes ? "yes" : "no",
    explanationKey: "primitive.explanation",
  };
}
