"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { useSearchParams } from "@/shared/i18n/navigation-client";
import { useMe } from "@/entities/user";
import { useDocumentStatusGuard } from "@/entities/document";
import { useProgressState } from "@/features/progress/api";
import { PartCards } from "./PartCards";
import { StageLog } from "./StageLog";
import { KeyTerms } from "./KeyTerms";
import { ActionLink, PageShell, Surface } from "@/shared/ui";
import styles from "./ProgressFeature.module.css";

export function ProgressFeature({ documentId }: { documentId: string }) {
  const t = useTranslations("progress");
  const tCommon = useTranslations("common");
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
  const [cachedDataUpdatedAt] = useState(documentQuery.dataUpdatedAt);
  const hasEntrySnapshot = documentQuery.dataUpdatedAt !== cachedDataUpdatedAt;
  const handleRetry = () => {
    void documentQuery.refetch();
    reconnect();
  };

  // Wait for the entry request before showing an outcome from the cache.
  if (isLoading || (!hasEntrySnapshot && documentQuery.isFetching)) {
    return (
      <PageShell title={t("title")}>
        <ProgressSkeleton tCommon={tCommon} />
      </PageShell>
    );
  }

  if (
    (error && !documentQuery.data) ||
    (!hasEntrySnapshot && documentQuery.isError)
  ) {
    return (
      <PageShell title={t("title")}>
        <Surface>
          <div className={styles.errorState} role="alert">
            <h2 className={styles.errorTitle}>{t("documentLoadFailed")}</h2>
            <p className={styles.errorMessage}>{t("documentLoadFailed")}</p>
            <div className={styles.errorActions}>
              <button
                type="button"
                className={`${styles.actionButton} ${styles.primary}`}
                onClick={handleRetry}
              >
                {t("retryButton")}
              </button>
              <ActionLink
                href="/materials"
                variant="secondary"
                className={styles.actionButton}
              >
                {tCommon("back")}
              </ActionLink>
            </div>
          </div>
        </Surface>
      </PageShell>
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

  return (
    <PageShell
      title={t("title")}
      description={
        finished
          ? undefined
          : t(notifyByEmail ? "canClosePage" : "canCloseWithoutEmail")
      }
    >
      {finished && (
        <Surface
          title={t(outcome ? outcomeTitle[outcome] : "unknownOutcome")}
        >
          {refunded > 0 && (
            <p role="status">{t("refundedParts", { count: refunded })}</p>
          )}
          {canRetry && (
            <ActionLink href={retryHref}>{t("retryTopics")}</ActionLink>
          )}
        </Surface>
      )}
      {state.errorCode && (
        <p role="alert">
          {tErrors.has(state.errorCode)
            ? tErrors(state.errorCode)
            : tErrors("unknown_error")}
        </p>
      )}
      {state.eta !== null && <p>{t("etaRemaining", { seconds: state.eta })}</p>}
      {!finished && connectionLost && sseStatus === "closed" && (
        <div className={styles.connectionLostBanner} role="alert">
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
        <div className={styles.reconnectBanner} role="status">
          {t("reconnecting")}
        </div>
      )}

      <Surface title={t("stageLogTitle")}>
        <StageLog entries={state.stageLog} />
      </Surface>

      <Surface title={t("partsTitle")}>
        <PartCards parts={currentParts} />
      </Surface>

      {previousParts.length > 0 && (
        <Surface title={t("previousParts")}>
          <PartCards parts={previousParts} />
        </Surface>
      )}

      <Surface title={t("keyTermsTitle")} muted>
        <KeyTerms terms={state.keyTerms} />
      </Surface>

      <div className={styles.actions}>
        <ActionLink href="/materials" variant="secondary">
          {t("backToMaterials")}
        </ActionLink>
      </div>
    </PageShell>
  );
}

interface ProgressSkeletonProps {
  tCommon: ReturnType<typeof useTranslations>;
}

function ProgressSkeleton({ tCommon }: ProgressSkeletonProps) {
  return (
    <div
      className={styles.skeleton}
      role="status"
      aria-label={tCommon("loading")}
    >
      <Surface>
        <div className={styles.skeletonStageLog}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className={styles.skeletonStageItem} />
          ))}
        </div>
      </Surface>
      <Surface>
        <div className={styles.skeletonParts}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className={styles.skeletonPartItem} />
          ))}
        </div>
      </Surface>
      <Surface>
        <div className={styles.skeletonKeyTerms} />
      </Surface>
    </div>
  );
}
