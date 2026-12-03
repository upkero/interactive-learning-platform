"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { useRouter } from "@/shared/i18n/navigation-client";
import { useDocumentStatusGuard } from "@/entities/document";
import { useApiErrorMessage } from "@/shared/api";
import { useParsingProgress } from "../api";
import { ActionLink } from "@/shared/ui";
import styles from "./ParsingCard.module.css";

export function ParsingCard({ documentId }: { documentId: string }) {
  const t = useTranslations("upload");
  const tErrors = useTranslations("errors");
  const tCommon = useTranslations("common");
  const tProgress = useTranslations("progress");

  const router = useRouter();

  const [parsingProgress, setParsingProgress] = useState(0);
  const [currentStage, setCurrentStage] = useState("");
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const { status, isLoading, error, hasRedirected } = useDocumentStatusGuard({
    documentId,
    currentStep: "upload",
  });
  const documentError = useApiErrorMessage(error);
  const isParsing = status === "uploaded" || status === "parsing";
  const { documentQuery, sseStatus } = useParsingProgress(
    documentId,
    isParsing,
    ({ event, data }) => {
      if (event === "stage") {
        if (typeof data.progress === "number")
          setParsingProgress(data.progress);
        if (typeof data.stage === "string") setCurrentStage(data.stage);
      } else if (event === "error") {
        setErrorCode(data.error_code ?? "parse_failed");
      }
    }
  );

  const parseError = documentQuery.data?.error_code ?? errorCode;
  const isParsed = status === "parsed";

  if (hasRedirected && !parseError) return null;

  const handleReplaceFile = () => {
    router.replace("/upload");
  };

  if (isLoading) {
    return (
      <div className={styles.card} role="status" aria-live="polite">
        <div className={styles.skeleton}>
          <div className={styles.skeletonTitle} />
          <div className={styles.skeletonBar} />
          <div className={styles.skeletonText} />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className={styles.card} role="alert">
        <div className={styles.errorState}>
          <h2 className={styles.errorTitle}>{t("parsingFailed")}</h2>
          <p className={styles.errorMessage}>{documentError}</p>
          <div className={styles.errorActions}>
            <ActionLink
              href="/materials"
              variant="secondary"
              className={styles.actionButton}
            >
              {tCommon("back")}
            </ActionLink>
          </div>
        </div>
      </div>
    );
  }

  if (parseError) {
    return (
      <div className={styles.card} role="alert">
        <div className={styles.errorState}>
          <h2 className={styles.errorTitle}>{t("parsingFailed")}</h2>
          <p className={styles.errorMessage}>
            {tErrors.has(parseError)
              ? tErrors(parseError)
              : tErrors("unknown_error")}
          </p>
          <div className={styles.errorActions}>
            <button
              type="button"
              className={`${styles.actionButton} ${styles.primary}`}
              onClick={handleReplaceFile}
            >
              {t("replaceFileButton")}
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
      </div>
    );
  }

  const progress = isParsed ? 100 : parsingProgress;
  return (
    <div className={styles.card} role="status" aria-live="polite">
      <h2 className={styles.title}>{t("parsingTitle")}</h2>

      <div className={styles.progressWrapper}>
        <div
          className={styles.progressBar}
          role="progressbar"
          aria-valuenow={progress}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={t("parsingTitle")}
        >
          <div
            className={styles.progressFill}
            style={{ width: `${String(progress)}%` }}
          />
        </div>
        <span className={styles.progressText}>{progress}%</span>
      </div>

      {!isParsed && currentStage && t.has(`stages.${currentStage}`) && (
        <p className={styles.stageText}>{t(`stages.${currentStage}`)}</p>
      )}

      {isParsed && (
        <div className={styles.errorActions}>
          <ActionLink href={`/documents/${documentId}/topics`}>
            {tCommon("next")}
          </ActionLink>
        </div>
      )}

      {sseStatus === "reconnecting" && (
        <div className={styles.reconnectBanner} role="status">
          {tProgress("connectionLost")}
        </div>
      )}
    </div>
  );
}
