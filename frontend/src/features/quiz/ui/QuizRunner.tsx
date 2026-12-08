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
import { QuizCard, QuizFeedback } from "@/entities/quiz";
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
  const resultRef = useRef<HTMLHeadingElement>(null);
  const focusQuestion = useRef(false);
  const part = partQuery.data;
  const quizzes = part?.content?.quizzes ?? [];
  const [selectedIndex, setSelectedIndex] = useState<number>();
  const [showResult, setShowResult] = useState(false);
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
  const answeredCount = quizzes.filter(({ key }) => attempts[key]).length;
  const complete = quizzes.length > 0 && answeredCount === quizzes.length;
  const showSummary = showResult && complete;
  const inFlight = useRef(false);
  const partQueryErrorMessage = useApiErrorMessage(partQuery.error);
  const submitError = useApiErrorMessage(failedAttempt?.error);

  useLayoutEffect(() => {
    if (showSummary) {
      resultRef.current?.focus();
    } else if (focusQuestion.current) {
      focusQuestion.current = false;
      questionRef.current?.focus();
    }
  }, [currentQuiz?.key, showSummary]);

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
        data-quiz-page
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
      <div data-quiz-page className={styles.errorState} role="alert">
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
      <div data-quiz-page className={styles.emptyState} role="status">
        <p>{t("emptyQuiz")}</p>
        <Link href={`/parts/${partId}`} className={styles.backLink}>
          {t("backToMaterial")}
        </Link>
      </div>
    );
  }

  const attempt = attempts[currentQuiz.key];
  const correctCount = quizzes.filter(
    ({ key }) => attempts[key]?.result.is_correct
  ).length;
  const backLink = (
    <Link href={`/parts/${partId}`} className={styles.backLink}>
      <span aria-hidden="true">←</span> {t("backToMaterial")}
    </Link>
  );

  return (
    <section className={styles.container} data-quiz-page>
      <header className={styles.header}>
        {!showSummary && backLink}
        <p className={styles.eyebrow}>{part.title}</p>
        <h1 className={styles.title}>{t("title")}</h1>
      </header>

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

      <div className={styles.layout}>
        <aside className={styles.overview} aria-labelledby={progressId}>
          {showSummary ? (
            <>
              <h2
                className={styles.panelTitle}
                id={progressId}
                tabIndex={-1}
                ref={resultRef}
              >
                {t("resultTitle")}
              </h2>
              <p className={styles.score}>
                {t("scoreSummary", {
                  correct: correctCount,
                  total: quizzes.length,
                })}
              </p>
              <button
                type="button"
                className={styles.primary}
                onClick={() => {
                  setAttempts({});
                  setFailedAttempt(undefined);
                  setShowResult(false);
                  navigateToQuestion(0);
                }}
              >
                {t("retryQuiz")}
              </button>
              {backLink}
            </>
          ) : (
            <>
              <h2
                className={styles.panelTitle}
                id={progressId}
                aria-live="polite"
              >
                {t("questionProgress", {
                  current: currentIndex + 1,
                  total: quizzes.length,
                })}
              </h2>
              <progress
                className={styles.progress}
                aria-labelledby={progressId}
                value={currentIndex + 1}
                max={quizzes.length}
              />
              <p className={styles.answered}>
                {t("answeredLabel", { count: answeredCount })}
              </p>
            </>
          )}
        </aside>

        {showSummary ? (
          <section className={styles.review}>
            <h2>{t("reviewTitle")}</h2>
            <ol className={styles.reviewList} role="list">
              {quizzes.map((quiz) => {
                const checkedAttempt = attempts[quiz.key];
                if (!checkedAttempt) return null;
                return (
                  <li className={styles.reviewItem} key={quiz.key}>
                    <h3>{quiz.prompt}</h3>
                    <QuizFeedback
                      quiz={quiz}
                      result={checkedAttempt.result}
                      answer={checkedAttempt.answer}
                    />
                  </li>
                );
              })}
            </ol>
          </section>
        ) : (
          <div className={styles.main}>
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

            <nav
              className={styles.navigation}
              aria-label={t("navigationLabel")}
            >
              <button
                type="button"
                className={styles.navBtn}
                onClick={() => {
                  navigateToQuestion(currentIndex - 1);
                }}
                disabled={currentIndex === 0 || submitMutation.isPending}
              >
                <span aria-hidden="true">←</span> {t("prevQuestion")}
              </button>
              {currentIndex < quizzes.length - 1 && (
                <button
                  type="button"
                  className={
                    attempt && !complete ? styles.primary : styles.navBtn
                  }
                  onClick={() => {
                    navigateToQuestion(currentIndex + 1);
                  }}
                  disabled={submitMutation.isPending}
                >
                  {t("nextQuestion")} <span aria-hidden="true">→</span>
                </button>
              )}
              {complete && (
                <button
                  type="button"
                  className={styles.primary}
                  onClick={() => {
                    setShowResult(true);
                  }}
                >
                  {t("finishQuiz")}
                </button>
              )}
            </nav>
          </div>
        )}
      </div>
    </section>
  );
}
