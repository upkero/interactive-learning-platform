"use client";

import { useRef, useState } from "react";
import {
  QuizCard,
  type Quiz,
  type QuizAttemptRequest,
  type QuizAttemptResponse,
} from "@/entities/quiz";
import { useApiErrorMessage } from "@/shared/api";
import { useSubmitQuizAttempt } from "../api";

type Answer = QuizAttemptRequest["answer"];

export function InlineQuiz({ partId, quiz }: { partId: string; quiz: Quiz }) {
  const submit = useSubmitQuizAttempt();
  const inFlight = useRef(false);
  const [attempt, setAttempt] = useState<{
    answer: Answer;
    result: QuizAttemptResponse;
  }>();
  const error = useApiErrorMessage(submit.error);

  async function check(answer: Answer) {
    if (inFlight.current || attempt) return;
    inFlight.current = true;
    try {
      const result = await submit.mutateAsync({
        partId,
        quizKey: quiz.key,
        answer,
      });
      setAttempt({ answer, result });
    } catch {
      // The mutation error is displayed by the card.
    } finally {
      inFlight.current = false;
    }
  }

  return (
    <QuizCard
      quiz={quiz}
      result={attempt?.result}
      submittedAnswer={attempt?.answer}
      pending={submit.isPending}
      error={submit.isError ? error : undefined}
      onSubmit={(answer) => void check(answer)}
    />
  );
}
