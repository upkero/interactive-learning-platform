"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/shared/i18n/navigation";
import { useRouter } from "@/shared/i18n/navigation-client";
import { useDocumentStatusGuard } from "@/entities/document";
import { useApiErrorMessage } from "@/shared/api";
import { useParsingProgress } from "../api";
import {
  UploadFileSize,
  UploadStage,
  type UploadFileDetails,
} from "./UploadStage";
import styles from "./UploadStage.module.css";

export function ParsingCard({
  documentId,
  file,
}: {
  documentId: string;
  file?: UploadFileDetails | null;
}) {
  const t = useTranslations("upload");
  const tErrors = useTranslations("errors");
  const tCommon = useTranslations("common");
  const tProgress = useTranslations("progress");
  const router = useRouter();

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
      if (event === "stage" && typeof data.stage === "string") {
        setCurrentStage(data.stage);
      } else if (event === "error") {
        setErrorCode(data.error_code ?? "parse_failed");
      }
    }
  );

  const isParsed = status === "parsed";
  const parseError = isParsed
    ? null
    : (documentQuery.data?.error_code ?? errorCode);
  const title = file?.name ?? documentQuery.data?.title;
  const stageKey = `stages.${currentStage}`;
  const statusText = isParsed
    ? t("parsingComplete")
    : status === "uploaded"
      ? t("parsingQueued")
      : t("parsingTitle");
  const stageText =
    !isLoading &&
    status === "parsing" &&
    currentStage !== "parsing" &&
    t.has(stageKey)
      ? t(stageKey)
      : null;

  if (hasRedirected && !parseError) return null;

  const errorMessage = error
    ? documentError
    : parseError &&
      (tErrors.has(parseError)
        ? tErrors(parseError)
        : tErrors("unknown_error"));

  return (
    <UploadStage state={errorMessage || isParsed ? "settled" : "working"}>
      {title && <h2 className={styles.heading}>{title}</h2>}
      {file && (
        <p className={styles.meta}>
          <UploadFileSize size={file.size} />
        </p>
      )}
      {errorMessage ? (
        <div role="alert">
          <p className={styles.meta}>
            {t(error ? "documentLoadFailed" : "parsingFailed")}
          </p>
          <p className={styles.error}>{errorMessage}</p>
        </div>
      ) : (
        <div className={styles.status} role="status">
          <p className={styles.meta}>
            {isLoading ? tCommon("loading") : statusText}
          </p>
          {stageText && <p className={styles.meta}>{stageText}</p>}
        </div>
      )}

      {error ? (
        <button
          type="button"
          className={styles.primary}
          onClick={() => void documentQuery.refetch()}
        >
          {tCommon("retry")}
        </button>
      ) : parseError ? (
        <button
          type="button"
          className={styles.primary}
          onClick={() => {
            router.replace("/upload");
          }}
        >
          {t("replaceFileButton")}
        </button>
      ) : isParsed ? (
        <Link
          className={styles.primary}
          href={`/documents/${documentId}/topics`}
        >
          {tCommon("next")} <span aria-hidden="true">→</span>
        </Link>
      ) : null}

      {!errorMessage && isParsing && sseStatus === "reconnecting" && (
        <p className={styles.meta} role="status">
          {tProgress("connectionLost")}
        </p>
      )}
    </UploadStage>
  );
}
