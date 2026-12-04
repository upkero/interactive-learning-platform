"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { SingleChoiceInput } from "./SingleChoiceInput";
import { MultipleChoiceInput } from "./MultipleChoiceInput";
import { OrderingInput } from "./OrderingInput";
import { NumericInput } from "./NumericInput";
import { QuizFeedback } from "./QuizFeedback";
import type { Quiz, QuizAttemptRequest, QuizAttemptResponse } from "../model";
import styles from "./QuizCard.module.css";

type Answer = QuizAttemptRequest["answer"];

interface QuizCardProps {
  quiz: Quiz;
  submittedAnswer?: Answer;
  result?: QuizAttemptResponse;
  pending?: boolean;
  error?: string;
  onSubmit: (answer: Answer) => void;
}

export function QuizCard({
  quiz,
  submittedAnswer,
  result,
  pending,
  error,
  onSubmit,
}: QuizCardProps) {
  const t = useTranslations("quiz");
  const [draft, setDraft] = useState<Answer | null>(() =>
    quiz.type === "ordering" ? quiz.items.map(({ id }) => id) : null
  );
  const answer = submittedAnswer ?? draft;
  const disabled = pending || Boolean(result);
  const valid = Array.isArray(answer)
    ? answer.length > 0
    : answer !== null && answer !== "";

  return (
    <article className={styles.card}>
      {quiz.type === "single_choice" && (
        <SingleChoiceInput
          quiz={quiz}
          value={typeof answer === "string" ? answer : ""}
          onChange={setDraft}
          disabled={disabled}
        />
      )}
      {quiz.type === "multiple_choice" && (
        <MultipleChoiceInput
          quiz={quiz}
          value={Array.isArray(answer) ? answer : []}
          onChange={setDraft}
          disabled={disabled}
        />
      )}
      {quiz.type === "ordering" && (
        <OrderingInput
          quiz={quiz}
          value={Array.isArray(answer) ? answer : []}
          onChange={setDraft}
          disabled={disabled}
        />
      )}
      {quiz.type === "numeric" && (
        <NumericInput
          quiz={quiz}
          value={typeof answer === "number" ? answer : null}
          onChange={setDraft}
          disabled={disabled}
        />
      )}
      {result ? (
        <QuizFeedback quiz={quiz} result={result} answer={answer} />
      ) : (
        <>
          {error && (
            <p className={styles.submitError} role="alert">
              {error}
            </p>
          )}
          <button
            type="button"
            className={styles.submitBtn}
            disabled={disabled || !valid}
            onClick={() => {
              if (valid && !disabled && answer !== null) onSubmit(answer);
            }}
          >
            {t("submitAnswer")}
          </button>
        </>
      )}
    </article>
  );
}
