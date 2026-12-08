"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { useSearchParams } from "@/shared/i18n/navigation-client";
import { useMe } from "@/entities/user";
import { useDocumentStatusGuard } from "@/entities/document";
import { useProgressState } from "../api";
import { PartCards, isActivePart, usePartStatusLabel } from "./PartCards";
import { StageLog } from "./StageLog";
import { KeyTerms } from "./KeyTerms";
import { ActionLink, WizardColumns } from "@/shared/ui";
import { useApiErrorMessage } from "@/shared/api";
import styles from "./ProgressFeature.module.css";

export function ProgressFeature({ documentId }: { documentId: string }) {
  const t = useTranslations("progress");
  const tCommon = useTranslations("common");
  const statusLabel = usePartStatusLabel();
  const tErrors = useTranslations("errors");
  const searchParams = useSearchParams();
  const me = useMe();
  const topics = searchParams.get("topics");
  const retryHref = `/documents/${documentId}/topics${topics ? `?topics=${encodeURIComponent(topics)}` : ""}`;

  const {
    isLoading,
    error,
    hasRedirected: guardRedirected,
  } = useDocumentStatusGuard({
    documentId,
    currentStep: "progress",
  });

  const { state, sseStatus, connectionLost, reconnect, documentQuery } =
    useProgressState(documentId);
  const loadError = useApiErrorMessage(documentQuery.error ?? error);
  const [cachedDataUpdatedAt] = useState(documentQuery.dataUpdatedAt);
  const hasEntrySnapshot = documentQuery.dataUpdatedAt !== cachedDataUpdatedAt;
  const handleRetry = () => {
    void documentQuery.refetch();
    reconnect();
  };

  // Wait for the entry request before showing an outcome from the cache.
  if (isLoading || (!hasEntrySnapshot && documentQuery.isFetching)) {
    return (
      <p className={styles.panel} role="status">
        {t("loading")}
      </p>
    );
  }

  if (
    (error && !documentQuery.data) ||
    (!hasEntrySnapshot && documentQuery.isError)
  ) {
    return (
      <div className={styles.panel}>
        <p role="alert">{loadError}</p>
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.retryButton}
            onClick={handleRetry}
          >
            {t("retryButton")}
          </button>
          <ActionLink href="/materials" variant="secondary">
            {tCommon("back")}
          </ActionLink>
        </div>
      </div>
    );
  }

  if (guardRedirected) {
    return null;
  }

  const latest = documentQuery.data?.latest_generation;
  const outcome = latest?.outcome;
  const finished = outcome
    ? outcome !== "generating"
    : state.documentStatus === "done" || state.documentStatus === "failed";
  const canRetry =
    (outcome === "failed" ||
      outcome === "partial" ||
      (!latest && documentQuery.data?.status === "failed")) &&
    documentQuery.data?.role === "owner" &&
    !documentQuery.data.error_code;
  const currentParts = latest
    ? state.parts.filter((part) => part.index >= latest.start_index)
    : state.parts;
  const previousParts = latest
    ? state.parts.filter((part) => part.index < latest.start_index)
    : [];
  const refunded = latest?.refunded_credits ?? 0;
  const outcomeTitle = {
    succeeded: "completedOutcome",
    partial: "partialOutcome",
    failed: "failedOutcome",
    generating: "unknownOutcome",
  } as const;
  const notifyByEmail =
    documentQuery.data?.role === "owner" && me.data?.notify_email;

  const readyCount = currentParts.filter(
    ({ status }) => status === "published"
  ).length;
  const activePart = currentParts.reduce<
    (typeof currentParts)[number] | undefined
  >(
    (current, part) =>
      isActivePart(part.status) &&
      (!current || (part.lastEventAt ?? 0) > (current.lastEventAt ?? 0))
        ? part
        : current,
    undefined
  );
  const currentStage = activePart
    ? statusLabel(activePart.status)
    : state.stageLog.findLast((entry) => entry.isDocumentStage)?.text;

  const hasQueuedParts = currentParts.some(({ status }) => status === "queued");

  return (
    <>
      <section className={styles.overview} aria-label={t("overviewTitle")}>
        <div className={styles.overviewBody} role="status">
          <p className={styles.eyebrow}>
            {t(finished ? "overviewTitle" : "currentStage")}
          </p>
          <h2>
            {finished
              ? t(outcome ? outcomeTitle[outcome] : "unknownOutcome")
              : (currentStage ??
                t(hasQueuedParts ? "queuedStage" : "waitingForStages"))}
          </h2>
          {!finished && activePart && (
            <p>{t("activePart", { title: activePart.title })}</p>
          )}
          {!finished && (
            <p>{t(notifyByEmail ? "canClosePage" : "canCloseWithoutEmail")}</p>
          )}
          {finished && refunded > 0 && (
            <p>{t("refundedParts", { count: refunded })}</p>
          )}
        </div>
        {currentParts.length > 0 && (
          <div className={styles.overviewCount} role="status">
            <span className={styles.eyebrow}>{t("readyParts")}</span>
            <strong>
              {t("readyPartsCount", {
                ready: readyCount,
                total: currentParts.length,
              })}
            </strong>
            {!finished && state.eta !== null && (
              <span>{t("etaRemaining", { seconds: state.eta })}</span>
            )}
          </div>
        )}
        {finished && canRetry && (
          <ActionLink className={styles.retryTopics} href={retryHref}>
            {t("retryTopics")}
          </ActionLink>
        )}
      </section>

      {state.errorCode && (
        <p className={styles.notice} role="alert">
          {tErrors.has(state.errorCode)
            ? tErrors(state.errorCode)
            : tErrors("unknown_error")}
        </p>
      )}

      {!finished && connectionLost && sseStatus === "closed" && (
        <div className={styles.notice} role="alert">
          <p>{t("connectionLost")}</p>
          <button
            type="button"
            className={styles.retryButton}
            onClick={handleRetry}
          >
            {t("retryButton")}
          </button>
        </div>
      )}

      {!finished && sseStatus === "reconnecting" && (
        <p className={styles.notice} role="status">
          {t("reconnecting")}
        </p>
      )}

      <WizardColumns
        summary={
          <aside className={styles.details}>
            <section className={styles.panel}>
              <h2>{t("stageLogTitle")}</h2>
              <StageLog entries={state.stageLog} />
            </section>
            <section className={styles.panel}>
              <h2>{t("keyTermsTitle")}</h2>
              <KeyTerms terms={state.keyTerms} />
            </section>
          </aside>
        }
      >
        <section className={styles.parts}>
          <h2>{t("partsTitle")}</h2>
          <PartCards parts={currentParts} startIndex={latest?.start_index} />
        </section>

        {previousParts.length > 0 && (
          <section className={styles.parts}>
            <h2>{t("previousParts")}</h2>
            <PartCards parts={previousParts} />
          </section>
        )}
      </WizardColumns>

      <div className={styles.actions}>
        <ActionLink href="/materials" variant="secondary">
          {t("backToMaterials")}
        </ActionLink>
      </div>
    </>
  );
}
