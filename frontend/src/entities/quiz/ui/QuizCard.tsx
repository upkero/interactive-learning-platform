"use client";

import { useId, useLayoutEffect, useRef, useState } from "react";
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
  focusRef?: React.RefObject<HTMLElement | null>;
  onSubmit: (answer: Answer) => void;
}

export function QuizCard({
  quiz,
  submittedAnswer,
  result,
  pending,
  error,
  focusRef,
  onSubmit,
}: QuizCardProps) {
  const t = useTranslations("quiz");
  const submitErrorId = useId();
  const feedbackRef = useRef<HTMLDivElement>(null);
  const submitRef = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  const [draft, setDraft] = useState<Answer | null>(() =>
    quiz.type === "ordering" ? quiz.items.map(({ id }) => id) : null
  );
  const answer = submittedAnswer ?? draft;
  const disabled = pending || Boolean(result);
  const valid = Array.isArray(answer)
    ? answer.length > 0
    : answer !== null && answer !== "";

  useLayoutEffect(() => {
    if (result && restoreFocus.current && document.activeElement === document.body) {
      feedbackRef.current?.focus();
    }
    if (result) restoreFocus.current = false;
  }, [result]);

  return (
    <article
      className={styles.card}
      ref={focusRef}
      tabIndex={focusRef ? -1 : undefined}
      aria-label={quiz.prompt}
    >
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
      <div ref={feedbackRef} role="status" aria-atomic="false" tabIndex={-1}>
        {result && <QuizFeedback quiz={quiz} result={result} answer={answer} />}
      </div>
      {!result && (
        <>
          {error && (
            <p id={submitErrorId} className={styles.submitError} role="alert">
              {error}
            </p>
          )}
          <button
            type="button"
            ref={submitRef}
            className={styles.submitBtn}
            disabled={!valid}
            aria-disabled={pending}
            aria-describedby={error ? submitErrorId : undefined}
            onClick={() => {
              if (valid && !disabled && answer !== null) {
                restoreFocus.current = document.activeElement === submitRef.current;
                onSubmit(answer);
              }
            }}
          >
            {t("submitAnswer")}
          </button>
        </>
      )}
    </article>
  );
}
