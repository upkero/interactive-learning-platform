"use client";

import { useTranslations } from "next-intl";
import type { Quiz, QuizAttemptRequest, QuizAttemptResponse } from "../model";
import { formatCorrectAnswer, formatOptionExplanations } from "../model";
import styles from "./QuizFeedback.module.css";

interface QuizFeedbackProps {
  quiz: Quiz;
  result: QuizAttemptResponse;
  answer: QuizAttemptRequest["answer"] | null;
}

export function QuizFeedback({ quiz, result, answer }: QuizFeedbackProps) {
  const t = useTranslations("quiz");
  const correctAnswer = formatCorrectAnswer(quiz, result.correct_answer);
  const selected =
    typeof answer === "string" ? [answer] : Array.isArray(answer) ? answer : [];
  const correct =
    typeof result.correct_answer === "string"
      ? [result.correct_answer]
      : Array.isArray(result.correct_answer)
        ? result.correct_answer
        : [];
  const options =
    quiz.type === "single_choice" || quiz.type === "multiple_choice"
      ? quiz.options
      : [];
  const explanations = formatOptionExplanations(
    quiz,
    result.option_explanations
  );
  const optionExplanations = options.flatMap(({ id, text }) =>
    selected.includes(id) &&
    !correct.includes(id) &&
    Object.hasOwn(explanations, id)
      ? [{ id, text, explanation: explanations[id] }]
      : []
  );

  return (
    <div
      className={`${styles.feedback} ${result.is_correct ? styles.correct : styles.incorrect}`}
      role="status"
      aria-live="polite"
    >
      <div className={styles.verdict}>
        {result.is_correct ? (
          <span className={styles.correctText}>{t("correct")}</span>
        ) : (
          <span className={styles.incorrectText}>{t("incorrect")}</span>
        )}
      </div>

      <div className={styles.correctAnswer}>
        <strong>{t("correctAnswer")}:</strong> {correctAnswer}
      </div>

      {result.explanation && (
        <div className={styles.explanation}>
          <strong>{t("explanationLabel")}:</strong> {result.explanation}
        </div>
      )}

      {optionExplanations.length > 0 && (
        <details className={styles.optionExplanations}>
          <summary>
            {t("explanationLabel")} ({t("optionsLabel")})
          </summary>
          <ul className={styles.explanationsList}>
            {optionExplanations.map(({ id, text, explanation }) => (
              <li key={id} className={styles.explanationItem}>
                <strong>{text}:</strong> {explanation}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
