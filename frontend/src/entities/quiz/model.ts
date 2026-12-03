"use client";

import type { components } from "@/shared/api/schema";

export type ChoiceQuiz = components["schemas"]["ChoiceQuiz"];
export type OrderingQuiz = components["schemas"]["OrderingQuiz"];
export type NumericQuiz = components["schemas"]["NumericQuiz"];

export type Quiz = ChoiceQuiz | OrderingQuiz | NumericQuiz;

export type QuizAttemptRequest = components["schemas"]["QuizAttemptRequest"];
export type QuizAttemptResponse = components["schemas"]["QuizAttemptResponse"];

export type ChoiceOption = components["schemas"]["ChoiceOption"];

export type QuizType = Quiz["type"];

export function formatCorrectAnswer(
  quiz: Quiz,
  correctAnswer: QuizAttemptResponse["correct_answer"]
): string {
  switch (quiz.type) {
    case "single_choice": {
      const answerId = String(correctAnswer);
      const option = quiz.options.find((o) => o.id === answerId);
      return option?.text ?? answerId;
    }
    case "multiple_choice": {
      if (!Array.isArray(correctAnswer)) return String(correctAnswer);
      // eslint-disable-next-line @typescript-eslint/no-unnecessary-type-assertion
      const answers = correctAnswer as string[];
      return answers
        .map((id) => {
          const option = quiz.options.find((o) => o.id === id);
          return option?.text ?? id;
        })
        .join(", ");
    }
    case "ordering": {
      if (!Array.isArray(correctAnswer)) return String(correctAnswer);
      // eslint-disable-next-line @typescript-eslint/no-unnecessary-type-assertion
      const answers = correctAnswer as string[];
      return answers
        .map((id, idx) => {
          const option = quiz.items.find((o) => o.id === id);
          // eslint-disable-next-line @typescript-eslint/restrict-template-expressions
          return `${idx + 1}. ${option?.text ?? id}`;
        })
        .join(" → ");
    }
    case "numeric": {
      const num = Number(correctAnswer);
      const unit = quiz.unit ? ` ${quiz.unit}` : "";
      // eslint-disable-next-line @typescript-eslint/restrict-template-expressions
      return Number.isNaN(num) ? String(correctAnswer) : `${num}${unit}`;
    }
    default: {
      const _exhaustive: never = quiz;
      throw new Error(`Unknown quiz type: ${String(_exhaustive)}`);
    }
  }
}

export function formatOptionExplanations(
  quiz: Quiz,
  optionExplanations: QuizAttemptResponse["option_explanations"]
): Record<string, string> {
  if (!optionExplanations) return {};

  if (
    typeof optionExplanations === "object" &&
    !Array.isArray(optionExplanations)
  ) {
    return optionExplanations;
  }

  if (Array.isArray(optionExplanations)) {
    const result: Record<string, string> = {};
    optionExplanations.forEach((exp, idx) => {
      let option: ChoiceOption | undefined;
      if (quiz.type === "ordering") {
        option = quiz.items[idx];
      } else if (
        quiz.type === "single_choice" ||
        quiz.type === "multiple_choice"
      ) {
        option = quiz.options[idx];
      }
      if (option) {
        result[option.id] = exp;
      }
    });
    return result;
  }

  return {};
}
