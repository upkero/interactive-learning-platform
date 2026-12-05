"use client";

import { useCallback, useId, useLayoutEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { ActionLink } from "@/shared/ui";
import { useUploadDocument, useImportGdocs } from "@/features/upload/api";
import { useRouter } from "@/shared/i18n/navigation-client";
import { ApiError } from "@/shared/api/errors";
import styles from "./UploadDropzone.module.css";

const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".md"];
const MAX_FILE_SIZE = 50 * 1024 * 1024; // 50 MB
const UPLOAD_MODES = ["file", "url"] as const;
const GOOGLE_DOCS_URL_PATTERN =
  /^https:\/\/docs\.google\.com\/document\/(?:u\/\d+\/)?d\/(?!e\/)[A-Za-z0-9][A-Za-z0-9_-]*(?:\/[^?\s]*)?(?:\?[^\s]*)?$/;

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes.toString()} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function validateFileExtension(file: File): string | null {
  const name = file.name.toLowerCase();
  const hasValidExtension = ALLOWED_EXTENSIONS.some((ext) =>
    name.endsWith(ext)
  );
  if (!hasValidExtension) {
    return "unsupported_file_type";
  }
  if (file.size > MAX_FILE_SIZE) {
    return "file_too_large";
  }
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

export function UploadDropzone() {
  const t = useTranslations("upload");
  const tErrors = useTranslations("errors");
  const tCommon = useTranslations("common");
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const chooseFileRef = useRef<HTMLButtonElement>(null);
  const removeFileRef = useRef<HTMLButtonElement>(null);
  const restoreFileFocus = useRef(false);
  const id = useId();
  const urlErrorId = `${id}-url-error`;
  const fileErrorId = `${id}-file-error`;
  const fileHintId = `${id}-file-hint`;

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [googleDocUrl, setGoogleDocUrl] = useState("");
  const [fileError, setFileError] = useState<string | null>(null);
  const [urlError, setUrlError] = useState<string | null>(null);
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
    const control = selectedFile ? removeFileRef.current : chooseFileRef.current;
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

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.currentTarget.classList.add(styles.dragOver);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.currentTarget.classList.remove(styles.dragOver);
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      e.currentTarget.classList.remove(styles.dragOver);
      if (isSubmitting) return;
      const file = e.dataTransfer.files[0];
      handleFileSelect(file);
    },
    [handleFileSelect, isSubmitting]
  );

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

  const handleSubmit = useCallback(async () => {
    if (activeTab === "file") {
      if (!selectedFile) {
        setFileError(t("noFileSelected"));
        return;
      }
      setIsSubmitting(true);
      setUploadProgress(0);
      setFileError(null);
      try {
        const formData = new FormData();
        formData.append("file", selectedFile);
        const document = await uploadMutation.mutateAsync(formData);
        router.replace(`/upload?document=${document.id}`);
      } catch (error) {
        if (error instanceof ApiError) {
          setFileError(
            tErrors.has(error.code)
              ? tErrors(error.code)
              : tErrors("unknown_error")
          );
        } else {
          setFileError(tErrors("unknown_error"));
        }
      } finally {
        setIsSubmitting(false);
        setUploadProgress(null);
      }
    } else {
      const urlErrorCode = validateGoogleDocsUrl(googleDocUrl);
      if (urlErrorCode) {
        setUrlError(
          urlErrorCode === "noUrlEntered"
            ? t(urlErrorCode)
            : tErrors(urlErrorCode)
        );
        return;
      }
      setIsSubmitting(true);
      setUrlError(null);
      try {
        const document = await importGdocsMutation.mutateAsync(
          googleDocUrl.trim()
        );
        router.replace(`/upload?document=${document.id}`);
      } catch (error) {
        if (error instanceof ApiError) {
          setUrlError(
            tErrors.has(error.code)
              ? tErrors(error.code)
              : tErrors("unknown_error")
          );
        } else {
          setUrlError(tErrors("unknown_error"));
        }
      } finally {
        setIsSubmitting(false);
      }
    }
  }, [
    activeTab,
    selectedFile,
    googleDocUrl,
    uploadMutation,
    importGdocsMutation,
    router,
    t,
    tErrors,
  ]);

  const fileDescription = [
    !selectedFile && fileHintId,
    fileError && fileErrorId,
  ]
    .filter(Boolean)
    .join(" ") || undefined;

  return (
    <div className={styles.container}>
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
            className={`${styles.tab} ${activeTab === tab ? styles.active : ""}`}
            onClick={() => {
              setActiveTab(tab);
            }}
            onKeyDown={(event) => {
              const { key } = event;
              if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(key)) return;
              event.preventDefault();
              const nextTab =
                key === "Home" || (key !== "End" && tab === "url")
                  ? "file"
                  : "url";
              setActiveTab(nextTab);
              document.getElementById(`${id}-${nextTab}-tab`)?.focus();
            }}
          >
            {t(tab === "file" ? "fileTab" : "urlLabel")}
          </button>
        ))}
      </div>

      <div
        id={`${id}-file-panel`}
        role="tabpanel"
        aria-labelledby={`${id}-file-tab`}
        hidden={activeTab !== "file"}
      >
        {activeTab === "file" && <div className={styles.fileTab}>
          <div
            data-testid="dropzone-area"
            className={`${styles.dropzone} ${selectedFile ? styles.hasFile : ""} ${isSubmitting ? styles.submitting : ""}`}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={handleFileInputClick}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.md"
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
              <div className={styles.fileInfo}>
                <span className={styles.fileName}>{selectedFile.name}</span>
                <span className={styles.fileSize}>
                  {formatFileSize(selectedFile.size)}
                </span>
                <button
                  ref={removeFileRef}
                  type="button"
                  className={styles.removeFile}
                  onClick={(e) => {
                    e.stopPropagation();
                    restoreFileFocus.current = true;
                    handleFileSelect(null);
                  }}
                  disabled={isSubmitting}
                  aria-label={t("replaceFileButton")}
                  aria-describedby={fileDescription}
                >
                  ×
                </button>
              </div>
            ) : (
              <>
                <button
                  ref={chooseFileRef}
                  type="button"
                  className={styles.dropzoneText}
                  onClick={(event) => {
                    event.stopPropagation();
                    handleFileInputClick();
                  }}
                  disabled={isSubmitting}
                  aria-describedby={fileDescription}
                >
                  {t("chooseFile")}
                </button>
                <p id={fileHintId} className={styles.dropzoneHint}>{t("dropzoneHint")}</p>
              </>
            )}
          </div>
          {uploadProgress !== null && (
            <div
              className={styles.progressWrapper}
              role="progressbar"
              aria-valuenow={uploadProgress}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label={t("uploadProgress")}
            >
              <div className={styles.progressBar}>
                <div
                  className={styles.progressFill}
                  style={{ width: `${String(uploadProgress)}%` }}
                />
              </div>
              <span className={styles.progressText}>{uploadProgress}%</span>
            </div>
          )}
          {fileError && (
            <p id={fileErrorId} className={styles.error} role="alert">
              {fileError}
            </p>
          )}
        </div>}
      </div>

      <div
        id={`${id}-url-panel`}
        role="tabpanel"
        aria-labelledby={`${id}-url-tab`}
        hidden={activeTab !== "url"}
      >
        {activeTab === "url" && <div className={styles.urlTab}>
          <div className={styles.urlInputWrapper}>
            <input
              type="url"
              value={googleDocUrl}
              onChange={handleUrlChange}
              placeholder={t("urlPlaceholder")}
              disabled={isSubmitting}
              className={styles.urlInput}
              aria-label={t("urlLabel")}
              aria-invalid={!!urlError}
              aria-describedby={urlError ? urlErrorId : undefined}
            />
          </div>
          {urlError && (
            <p id={urlErrorId} className={styles.error} role="alert">
              {urlError}
            </p>
          )}
        </div>}
      </div>

      <div className={styles.actions}>
        <ActionLink
          href={`/materials`}
          variant="secondary"
          disabled={isSubmitting}
        >
          {tCommon("cancel")}
        </ActionLink>
        <button
          type="button"
          className={`${styles.submitButton} ${isSubmitting ? styles.submitting : ""}`}
          onClick={() => {
            void handleSubmit();
          }}
          disabled={isSubmitting}
        >
          {isSubmitting
            ? tCommon("loading")
            : activeTab === "file"
              ? t("uploadButton")
              : t("importButton")}
        </button>
      </div>
    </div>
  );
}
