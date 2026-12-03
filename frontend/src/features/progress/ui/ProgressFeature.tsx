"use client";

import { useTranslations } from "next-intl";
import { useDocumentStatusGuard } from "@/entities/document";
import { useProgressState } from "@/features/progress/api";
import { PartCards } from "./PartCards";
import { StageLog } from "./StageLog";
import { KeyTerms } from "./KeyTerms";
import { PageShell } from "@/shared/ui/page-shell/PageShell";
import { Surface } from "@/shared/ui/surface/Surface";
import { ActionLink } from "@/shared/ui/action-link/ActionLink";
import styles from "./ProgressFeature.module.css";

export function ProgressFeature({ documentId }: { documentId: string }) {
  const t = useTranslations("progress");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");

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
  const handleRetry = () => {
    void documentQuery.refetch();
    reconnect();
  };

  // Loading state
  if (isLoading) {
    return (
      <PageShell title={t("title")}>
        <ProgressSkeleton tCommon={tCommon} />
      </PageShell>
    );
  }

  // Error state from document guard
  if (error) {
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

  // Fatal error from SSE
  if (state.errorCode) {
    return (
      <PageShell title={t("title")}>
        <Surface>
          <div className={styles.errorState} role="alert">
            <h2 className={styles.errorTitle}>{t("generationError")}</h2>
            <p className={styles.errorMessage}>
              {tErrors.has(state.errorCode)
                ? tErrors(state.errorCode)
                : tErrors("unknown_error")}
            </p>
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

  return (
    <PageShell title={t("title")} description={t("canClosePage")}>
      {state.eta !== null && <p>{t("etaRemaining", { seconds: state.eta })}</p>}
      {connectionLost && sseStatus === "closed" && (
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

      {sseStatus === "reconnecting" && (
        <div className={styles.reconnectBanner} role="status">
          {t("reconnecting")}
        </div>
      )}

      <Surface title={t("stageLogTitle")}>
        <StageLog entries={state.stageLog} />
      </Surface>

      <Surface title={t("partsTitle")}>
        <PartCards parts={state.parts} />
      </Surface>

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
