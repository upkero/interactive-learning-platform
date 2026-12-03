"use client";

import { useCallback, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { useDocument } from "@/entities/document";
import { useShareMaterial, type SharedWithOut } from "../api";
import { Dialog } from "@/shared/ui";
import { useApiErrorMessage } from "@/shared/api";
import styles from "./ShareDialog.module.css";

interface ShareDialogProps {
  documentId: string;
  isOpen: boolean;
  onClose: () => void;
}

export function ShareDialog({ documentId, isOpen, onClose }: ShareDialogProps) {
  const t = useTranslations("share");
  const tCommon = useTranslations("common");

  const [email, setEmail] = useState("");
  const [emailError, setEmailError] = useState<string | null>(null);

  const documentQuery = useDocument(documentId, { enabled: isOpen });
  const shareMutation = useShareMaterial();
  const documentError = useApiErrorMessage(documentQuery.error);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const mutationError = useApiErrorMessage(submitError);
  const inFlight = useRef(false);

  const document = documentQuery.data;
  const isOwner = document?.role === "owner";
  const sharedUsers =
    document && isOwner && document.shared_with ? document.shared_with : [];

  const handleClose = useCallback(() => {
    setEmail("");
    setEmailError(null);
    setSubmitError(null);
    onClose();
  }, [onClose]);

  const handleShare = useCallback(
    async (e: React.SubmitEvent<HTMLFormElement>) => {
      e.preventDefault();
      if (inFlight.current || !isOwner) return;
      setEmailError(null);
      setSubmitError(null);
      const recipient = email.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient)) {
        setEmailError(t("invalidEmail"));
        return;
      }

      inFlight.current = true;
      try {
        await shareMutation.mutateAsync({ documentId, email: recipient });
        setEmail("");
      } catch (error) {
        setSubmitError(error);
      } finally {
        inFlight.current = false;
      }
    },
    [documentId, email, isOwner, shareMutation, t]
  );

  if (!isOpen || document?.role === "shared") return null;
  if (!document) {
    return (
      <Dialog isOpen onClose={handleClose} title={t("title")}>
        {documentQuery.isError ? (
          <div role="alert">
            <p>{documentError}</p>
            <button type="button" onClick={() => void documentQuery.refetch()}>
              {tCommon("retry")}
            </button>
          </div>
        ) : (
          <p role="status">{tCommon("loading")}</p>
        )}
      </Dialog>
    );
  }
  const inputError = emailError ?? (submitError ? mutationError : null);

  // At this point, document is guaranteed to be non-null and isOwner is true
  const docTitle = document.title;
  const docPartsCount = document.parts.length;

  return (
    <Dialog isOpen={isOpen} onClose={handleClose} title={t("title")} size="md">
      <div className={styles.container}>
        <div className={styles.documentInfo}>
          <h3 className={styles.documentTitle}>{docTitle}</h3>
          <p className={styles.partsCount}>
            {t("partsCount", { count: docPartsCount })}
          </p>
        </div>

        <p className={styles.warning} role="note">
          {t("recipientNote")}
        </p>

        <form
          noValidate
          onSubmit={(e) => {
            void handleShare(e);
          }}
          className={styles.form}
        >
          <div className={styles.inputGroup}>
            <label htmlFor="share-email" className={styles.label}>
              {t("emailLabel")}
            </label>
            <input
              type="email"
              id="share-email"
              className={`${styles.emailInput} ${inputError ? styles.error : ""}`}
              placeholder={t("emailPlaceholder")}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setEmailError(null);
                setSubmitError(null);
              }}
              disabled={shareMutation.isPending}
              aria-describedby={inputError ? "email-error" : undefined}
              aria-invalid={!!inputError}
              autoFocus
            />
            {inputError && (
              <p id="email-error" className={styles.inputError} role="alert">
                {inputError}
              </p>
            )}
          </div>
          <button
            type="submit"
            className={`${styles.actionButton} ${styles.primary}`}
            disabled={shareMutation.isPending || !email.trim()}
          >
            {shareMutation.isPending ? tCommon("loading") : t("grantButton")}
          </button>
        </form>

        <section
          className={styles.sharedSection}
          aria-labelledby="shared-with-heading"
        >
          <h3 id="shared-with-heading" className={styles.sectionTitle}>
            {t("sharedWithTitle")}
          </h3>
          {sharedUsers.length > 0 ? (
            <ul className={styles.sharedList} role="list">
              {sharedUsers.map((user: SharedWithOut) => (
                <li key={user.email} className={styles.sharedItem}>
                  <div className={styles.sharedUserInfo}>
                    <span className={styles.sharedUserAvatar}>
                      <svg
                        width="20"
                        height="20"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                      >
                        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
                        <circle cx="12" cy="7" r="4" />
                      </svg>
                    </span>
                    <div className={styles.sharedUserDetails}>
                      <span className={styles.sharedUserName}>
                        {user.display_name ?? user.email}
                      </span>
                      <span className={styles.sharedUserEmail}>
                        {user.email}
                      </span>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className={styles.emptyShared}>{t("sharedWithNone")}</p>
          )}
        </section>
      </div>
    </Dialog>
  );
}
