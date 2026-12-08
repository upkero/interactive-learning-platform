"use client";

import { useCallback, useId, useLayoutEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { useUploadDocument, useImportGdocs } from "../api";
import { useRouter } from "@/shared/i18n/navigation-client";
import { ApiError } from "@/shared/api/errors";
import {
  UploadFileSize,
  UploadStage,
  type UploadFileDetails,
} from "./UploadStage";
import styles from "./UploadDropzone.module.css";
import stage from "./UploadStage.module.css";

const MEBIBYTE = 1024 ** 2;
// Defaults from backend/src/app/core/settings/upload.py.
const FILE_LIMITS = new Map([
  [".pdf", 50 * MEBIBYTE],
  [".docx", 50 * MEBIBYTE],
  [".md", 5 * MEBIBYTE],
]);
const UPLOAD_MODES = ["file", "url"] as const;
const GOOGLE_DOCS_URL_PATTERN =
  /^https:\/\/docs\.google\.com\/document\/(?:u\/\d+\/)?d\/(?!e\/)[A-Za-z0-9][A-Za-z0-9_-]*(?:\/[^?\s]*)?(?:\?[^\s]*)?$/;

function validateFileExtension(file: File): string | null {
  const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  const limit = FILE_LIMITS.get(extension);
  if (limit === undefined) return "unsupported_file_type";
  if (file.size > limit) return "file_too_large";
  return null;
}

function validateGoogleDocsUrl(url: string): string | null {
  const trimmed = url.trim();
  if (!trimmed) return "noUrlEntered";
  if (!GOOGLE_DOCS_URL_PATTERN.test(trimmed)) {
    return "invalid_gdocs_url";
  }
  return null;
}

function toFileFormData(file: File) {
  const data = new FormData();
  data.append("file", file);
  return data;
}

export function UploadDropzone({
  onCreated,
}: {
  onCreated?: (documentId: string, file: UploadFileDetails | null) => void;
}) {
  const t = useTranslations("upload");
  const tErrors = useTranslations("errors");
  const tCommon = useTranslations("common");
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const chooseFileRef = useRef<HTMLButtonElement>(null);
  const uploadButtonRef = useRef<HTMLButtonElement>(null);
  const restoreFileFocus = useRef(false);
  const id = useId();
  const urlErrorId = `${id}-url-error`;
  const fileErrorId = `${id}-file-error`;
  const fileHintId = `${id}-file-hint`;

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [googleDocUrl, setGoogleDocUrl] = useState("");
  const [fileError, setFileError] = useState<string | null>(null);
  const [urlError, setUrlError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [activeTab, setActiveTab] = useState<"file" | "url">("file");

  const uploadMutation = useUploadDocument({
    onProgress: (percent) => {
      setUploadProgress(percent);
    },
  });
  const importGdocsMutation = useImportGdocs();

  useLayoutEffect(() => {
    if (!restoreFileFocus.current) return;
    restoreFileFocus.current = false;
    const control = selectedFile
      ? uploadButtonRef.current
      : chooseFileRef.current;
    control?.focus();
  }, [selectedFile, fileError]);

  const handleFileSelect = useCallback(
    (file: File | null) => {
      setFileError(null);
      if (!file) {
        setSelectedFile(null);
        if (fileInputRef.current) fileInputRef.current.value = "";
        return;
      }
      const errorCode = validateFileExtension(file);
      if (errorCode) {
        setFileError(tErrors(errorCode));
        setSelectedFile(null);
      } else {
        setSelectedFile(file);
      }
    },
    [tErrors]
  );

  const handleDragOver = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (isSubmitting || !event.dataTransfer.types.includes("Files")) {
      event.dataTransfer.dropEffect = "none";
      return;
    }
    event.dataTransfer.dropEffect = "copy";
    setIsDragging(true);
  };

  const handleDragLeave = (event: React.DragEvent<HTMLDivElement>) => {
    if (
      event.relatedTarget instanceof Node &&
      event.currentTarget.contains(event.relatedTarget)
    )
      return;
    setIsDragging(false);
  };

  const handleDrop = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files.item(0);
    if (!isSubmitting && file) handleFileSelect(file);
  };

  const handleUrlChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      setGoogleDocUrl(e.target.value);
      setUrlError(null);
    },
    []
  );

  const handleFileInputClick = useCallback(() => {
    if (!isSubmitting) fileInputRef.current?.click();
  }, [isSubmitting]);

  const handleFileInputChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (!file) return;
      restoreFileFocus.current =
        document.activeElement === chooseFileRef.current;
      handleFileSelect(file);
      // Selecting the same file again must still dispatch a change.
      e.target.value = "";
    },
    [handleFileSelect]
  );

  const handleSubmit = async () => {
    if (isSubmitting) return;

    const url = googleDocUrl.trim();
    const isFile = activeTab === "file";
    if (isFile && !selectedFile) return;

    const urlErrorCode = isFile ? null : validateGoogleDocsUrl(url);
    if (urlErrorCode) {
      setUrlError(
        urlErrorCode === "noUrlEntered"
          ? t(urlErrorCode)
          : tErrors(urlErrorCode)
      );
      return;
    }

    const setError = isFile ? setFileError : setUrlError;
    setError(null);
    setIsSubmitting(true);
    try {
      const file = isFile ? selectedFile : null;
      const result = await (file
        ? uploadMutation.mutateAsync(toFileFormData(file))
        : importGdocsMutation.mutateAsync(url));
      onCreated?.(result.id, file && { name: file.name, size: file.size });
      router.replace(`/upload?document=${result.id}`);
    } catch (error) {
      setError(
        error instanceof ApiError && tErrors.has(error.code)
          ? tErrors(error.code)
          : tErrors("unknown_error")
      );
      setIsSubmitting(false);
      setUploadProgress(null);
    }
  };

  const fileDescription =
    [!selectedFile && fileHintId, fileError && fileErrorId]
      .filter(Boolean)
      .join(" ") || undefined;

  return (
    <form
      className={styles.container}
      onSubmit={(event) => {
        event.preventDefault();
        void handleSubmit();
      }}
      noValidate
    >
      <div className={styles.tabs} role="tablist" aria-label={t("title")}>
        {UPLOAD_MODES.map((tab) => (
          <button
            type="button"
            key={tab}
            id={`${id}-${tab}-tab`}
            role="tab"
            aria-selected={activeTab === tab}
            aria-controls={`${id}-${tab}-panel`}
            tabIndex={activeTab === tab ? 0 : -1}
            className={styles.tab}
            disabled={isSubmitting}
            onClick={() => {
              setActiveTab(tab);
            }}
            onKeyDown={(event) => {
              const { key } = event;
              if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(key))
                return;
              event.preventDefault();
              const nextTab =
                key === "Home" || (key !== "End" && tab === "url")
                  ? "file"
                  : "url";
              setActiveTab(nextTab);
              document.getElementById(`${id}-${nextTab}-tab`)?.focus();
            }}
          >
            {t(tab === "file" ? "fileTab" : "urlTab")}
          </button>
        ))}
      </div>

      <div
        id={`${id}-file-panel`}
        role="tabpanel"
        aria-labelledby={`${id}-file-tab`}
        hidden={activeTab !== "file"}
      >
        {activeTab === "file" && (
          <UploadStage
            data-testid="dropzone-area"
            className={`${styles.dropzone} ${isDragging ? styles.dragOver : ""}`}
            state={
              isSubmitting ? "working" : selectedFile ? "selected" : "idle"
            }
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={selectedFile ? undefined : handleFileInputClick}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept={[...FILE_LIMITS.keys()].join(",")}
              onChange={handleFileInputChange}
              onClick={(event) => {
                event.stopPropagation();
              }}
              disabled={isSubmitting}
              className={styles.fileInput}
              aria-label={t("dropzoneTitle")}
              aria-invalid={Boolean(fileError)}
              aria-describedby={fileDescription}
              tabIndex={-1}
            />
            {selectedFile ? (
              <>
                <h2 className={stage.heading}>{selectedFile.name}</h2>
                <p className={stage.meta}>
                  <UploadFileSize size={selectedFile.size} />
                </p>
                <div className={stage.actions}>
                  <button
                    ref={uploadButtonRef}
                    type="submit"
                    className={stage.primary}
                    disabled={isSubmitting}
                  >
                    {isSubmitting ? t("uploadProgress") : t("uploadButton")}
                  </button>
                  <button
                    type="button"
                    className={stage.secondary}
                    onClick={() => {
                      restoreFileFocus.current = true;
                      handleFileSelect(null);
                    }}
                    disabled={isSubmitting}
                    aria-describedby={fileDescription}
                  >
                    {t("replaceFileButton")}
                  </button>
                </div>
                {isSubmitting && (
                  <div className={styles.transfer}>
                    <progress
                      className={styles.progress}
                      value={uploadProgress ?? undefined}
                      max={100}
                      aria-label={t("uploadProgress")}
                    />
                    {uploadProgress !== null && <span>{uploadProgress}%</span>}
                  </div>
                )}
              </>
            ) : (
              <>
                <h2 className={stage.heading}>{t("dropPrompt")}</h2>
                <p id={fileHintId} className={stage.meta}>
                  {t("dropzoneHint")}
                </p>
                <button
                  ref={chooseFileRef}
                  type="button"
                  className={stage.primary}
                  onClick={(event) => {
                    event.stopPropagation();
                    handleFileInputClick();
                  }}
                  aria-describedby={fileDescription}
                >
                  <span aria-hidden="true">↑</span> {t("chooseFile")}
                </button>
              </>
            )}
            {fileError && (
              <p id={fileErrorId} className={stage.error} role="alert">
                {fileError}
              </p>
            )}
          </UploadStage>
        )}
      </div>

      <div
        id={`${id}-url-panel`}
        role="tabpanel"
        aria-labelledby={`${id}-url-tab`}
        hidden={activeTab !== "url"}
      >
        {activeTab === "url" && (
          <UploadStage state={isSubmitting ? "working" : "idle"}>
            <h2 className={stage.heading}>
              <label htmlFor={`${id}-url`}>{t("urlLabel")}</label>
            </h2>
            <p className={stage.meta}>{t("urlHint")}</p>
            <input
              id={`${id}-url`}
              type="url"
              value={googleDocUrl}
              onChange={handleUrlChange}
              placeholder={t("urlPlaceholder")}
              disabled={isSubmitting}
              className={styles.urlInput}
              aria-invalid={Boolean(urlError)}
              aria-describedby={urlError ? urlErrorId : undefined}
            />
            <button
              type="submit"
              className={stage.primary}
              disabled={isSubmitting}
            >
              {isSubmitting ? tCommon("loading") : t("importButton")}
            </button>
            {urlError && (
              <p id={urlErrorId} className={stage.error} role="alert">
                {urlError}
              </p>
            )}
          </UploadStage>
        )}
      </div>
    </form>
  );
}
