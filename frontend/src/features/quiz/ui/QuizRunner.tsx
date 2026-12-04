"use client";

import { useId, useLayoutEffect, useState, useRef } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/shared/i18n/navigation";
import { isTerminalLoadError, usePart } from "@/entities/part";
import {
  useSubmitQuizAttempt,
  type QuizAttemptRequest,
  type QuizAttemptResponse,
} from "../api";
import { QuizCard } from "@/entities/quiz";
import { useApiErrorMessage } from "@/shared/api";
import styles from "./QuizRunner.module.css";

interface QuizRunnerProps {
  partId: string;
  initialQuizKey?: string;
}

type Answer = QuizAttemptRequest["answer"];

export function QuizRunner({ partId, initialQuizKey }: QuizRunnerProps) {
  const t = useTranslations("quiz");
  const tCommon = useTranslations("common");
  const partQuery = usePart(partId);
  const submitMutation = useSubmitQuizAttempt();
  const progressId = useId();
  const questionRef = useRef<HTMLElement>(null);
  const focusQuestion = useRef(false);
  const part = partQuery.data;
  const quizzes = part?.content?.quizzes ?? [];
  const [selectedIndex, setSelectedIndex] = useState<number>();
  const initialIndex = quizzes.findIndex((quiz) => quiz.key === initialQuizKey);
  const currentIndex = Math.max(
    0,
    Math.min(selectedIndex ?? initialIndex, quizzes.length - 1)
  );
  const currentQuiz = quizzes.at(currentIndex);
  const [attempts, setAttempts] = useState<
    Partial<Record<string, { answer: Answer; result: QuizAttemptResponse }>>
  >({});
  const [failedAttempt, setFailedAttempt] = useState<{
    key: string;
    error: unknown;
  }>();
  const inFlight = useRef(false);
  const partQueryErrorMessage = useApiErrorMessage(partQuery.error);
  const submitError = useApiErrorMessage(failedAttempt?.error);

  useLayoutEffect(() => {
    if (!focusQuestion.current) return;
    focusQuestion.current = false;
    questionRef.current?.focus();
  }, [currentQuiz?.key]);

  function navigateToQuestion(index: number) {
    focusQuestion.current = true;
    setSelectedIndex(index);
  }

  async function handleSubmit(quizKey: string, answer: Answer) {
    if (inFlight.current || attempts[quizKey]) return;
    inFlight.current = true;
    setFailedAttempt(undefined);
    try {
      const result = await submitMutation.mutateAsync({
        partId,
        quizKey,
        answer,
      });
      setAttempts((previous) => ({
        ...previous,
        [quizKey]: { answer, result },
      }));
    } catch (error) {
      setFailedAttempt({ key: quizKey, error });
    } finally {
      inFlight.current = false;
    }
  }

  if (partQuery.isPending) {
    return (
      <div
        className={styles.skeleton}
        role="status"
        aria-label={tCommon("loading")}
      >
        <div className={styles.skeletonCard} />
        <div className={styles.skeletonCard} />
        <div className={styles.skeletonCard} />
      </div>
    );
  }

  if (partQuery.isError && (!part || isTerminalLoadError(partQuery.error))) {
    return (
      <div className={styles.errorState} role="alert">
        <h2 className={styles.errorTitle}>{t("loadError")}</h2>
        <p className={styles.errorMessage}>{partQueryErrorMessage}</p>
        <button
          type="button"
          className={styles.retryBtn}
          onClick={() => void partQuery.refetch()}
        >
          {tCommon("retry")}
        </button>
        <Link href={`/parts/${partId}`} className={styles.backLink}>
          {t("backToMaterial")}
        </Link>
      </div>
    );
  }

  if (!part || !currentQuiz) {
    return (
      <div className={styles.emptyState} role="status">
        <p>{t("emptyQuiz")}</p>
        <Link href={`/parts/${partId}`} className={styles.backLink}>
          {t("backToMaterial")}
        </Link>
      </div>
    );
  }

  const attempt = attempts[currentQuiz.key];
  const progressPercent = ((currentIndex + 1) / quizzes.length) * 100;

  return (
    <div className={styles.container}>
      <header className={styles.header}>
        <h1 className={styles.title}>{part.title}</h1>
        <div className={styles.progress}>
          <span className={styles.progressText} id={progressId} role="status">
            {t("questionProgress", {
              current: currentIndex + 1,
              total: quizzes.length,
            })}
          </span>
          <div
            className={styles.progressBar}
            role="progressbar"
            aria-labelledby={progressId}
            aria-valuenow={currentIndex + 1}
            aria-valuemin={1}
            aria-valuemax={quizzes.length}
          >
            <div
              className={styles.progressFill}
              style={{ width: `${String(progressPercent)}%` }}
            />
          </div>
        </div>
      </header>

      <div className={styles.main}>
        {partQuery.isError && (
          <div className={styles.refreshError} role="alert">
            <p>{partQueryErrorMessage}</p>
            <button
              type="button"
              className={styles.retryBtn}
              onClick={() => void partQuery.refetch()}
            >
              {tCommon("retry")}
            </button>
          </div>
        )}

        <QuizCard
          key={currentQuiz.key}
          quiz={currentQuiz}
          focusRef={questionRef}
          result={attempt?.result}
          submittedAnswer={attempt?.answer}
          pending={submitMutation.isPending}
          error={
            failedAttempt?.key === currentQuiz.key ? submitError : undefined
          }
          onSubmit={(answer) => void handleSubmit(currentQuiz.key, answer)}
        />

        <nav className={styles.navigation} aria-label={t("navigationLabel")}>
          <button
            type="button"
            className={`${styles.navBtn} ${styles.prevBtn}`}
            onClick={() => {
              navigateToQuestion(currentIndex - 1);
            }}
            disabled={currentIndex === 0 || submitMutation.isPending}
          >
            {t("prevQuestion")}
          </button>
          {currentIndex < quizzes.length - 1 && (
            <button
              type="button"
              className={`${styles.navBtn} ${styles.nextBtn}`}
              onClick={() => {
                navigateToQuestion(currentIndex + 1);
              }}
              disabled={submitMutation.isPending}
            >
              {t("nextQuestion")}
            </button>
          )}
        </nav>

        <Link href={`/parts/${partId}`} className={styles.backLink}>
          {t("backToMaterial")}
        </Link>
      </div>
    </div>
  );
}
