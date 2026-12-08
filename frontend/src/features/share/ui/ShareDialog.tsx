"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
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
  triggerRef?: React.RefObject<HTMLElement | null>;
}

export function ShareDialog({
  documentId,
  isOpen,
  onClose,
  triggerRef,
}: ShareDialogProps) {
  const t = useTranslations("share");
  const tCommon = useTranslations("common");

  const [email, setEmail] = useState("");
  const [sharedEmail, setSharedEmail] = useState<string | null>(null);
  const [emailError, setEmailError] = useState<string | null>(null);

  const documentQuery = useDocument(isOpen ? documentId : null);
  const shareMutation = useShareMaterial();
  const documentError = useApiErrorMessage(documentQuery.error);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const mutationError = useApiErrorMessage(submitError);
  const inFlight = useRef(false);
  const emailRef = useRef<HTMLInputElement>(null);
  const emailId = useId();
  const errorId = `${emailId}-error`;
  const sharedHeadingId = useId();

  const document = documentQuery.data;
  const isOwner = document?.role === "owner";
  const sharedUsers =
    document && isOwner && document.shared_with ? document.shared_with : [];

  useEffect(() => {
    if (isOpen && isOwner && !documentQuery.isError) emailRef.current?.focus();
  }, [documentQuery.isError, isOpen, isOwner]);

  const handleClose = useCallback(() => {
    setEmail("");
    setSharedEmail(null);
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
      setSharedEmail(null);
      const recipient = email.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient)) {
        setEmailError(t("invalidEmail"));
        emailRef.current?.focus();
        return;
      }

      inFlight.current = true;
      try {
        await shareMutation.mutateAsync({ documentId, email: recipient });
        setEmail("");
        setSharedEmail(recipient);
      } catch (error) {
        setSubmitError(error);
      } finally {
        inFlight.current = false;
      }
    },
    [documentId, email, isOwner, shareMutation, t]
  );

  if (!isOpen || document?.role === "shared") return null;
  const inputError = emailError ?? (submitError ? mutationError : null);

  return (
    <Dialog
      isOpen={isOpen}
      onClose={handleClose}
      title={t("title")}
      appearance="paper"
      triggerRef={triggerRef}
      initialFocusRef={emailRef}
    >
      {documentQuery.isError ? (
        <div className={styles.statePanel}>
          <p role="alert">{documentError}</p>
          <button
            type="button"
            className={styles.actionButton}
            onClick={() => void documentQuery.refetch()}
          >
            {tCommon("retry")}
          </button>
        </div>
      ) : document ? (
        <div className={styles.container}>
          <div className={styles.documentInfo}>
            <h3 className={styles.documentTitle}>{document.title}</h3>
            <p className={styles.partsCount}>
              {t("partsCount", { count: document.parts.length })}
            </p>
          </div>

          <form
            noValidate
            onSubmit={(e) => {
              void handleShare(e);
            }}
            className={styles.form}
          >
            <div className={styles.inputGroup}>
              <label htmlFor={emailId} className={styles.label}>
                {t("emailLabel")}
              </label>
              <input
                type="email"
                id={emailId}
                ref={emailRef}
                className={`${styles.emailInput} ${inputError ? styles.error : ""}`}
                placeholder={t("emailPlaceholder")}
                autoComplete="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  setSharedEmail(null);
                  setEmailError(null);
                  setSubmitError(null);
                }}
                disabled={shareMutation.isPending}
                aria-describedby={inputError ? errorId : undefined}
                aria-invalid={!!inputError}
              />
              {inputError && (
                <p id={errorId} className={styles.inputError} role="alert">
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

          <div className={styles.confirmation} role="status">
            {sharedEmail && t("grantSuccess", { email: sharedEmail })}
          </div>

          <p className={styles.note}>{t("recipientNote")}</p>

          <section
            className={styles.sharedSection}
            aria-labelledby={sharedHeadingId}
          >
            <h3 id={sharedHeadingId} className={styles.sectionTitle}>
              {t("sharedWithTitle")}
            </h3>
            {sharedUsers.length > 0 ? (
              <ul className={styles.sharedList} role="list">
                {sharedUsers.map((user: SharedWithOut) => (
                  <li key={user.email} className={styles.sharedItem}>
                    <div className={styles.sharedUserInfo}>
                      <span className={styles.sharedUserAvatar}>
                        <svg
                          aria-hidden="true"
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
                        {user.display_name && (
                          <span className={styles.sharedUserName}>
                            {user.display_name}
                          </span>
                        )}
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
      ) : (
        <p role="status">{tCommon("loading")}</p>
      )}
    </Dialog>
  );
}
