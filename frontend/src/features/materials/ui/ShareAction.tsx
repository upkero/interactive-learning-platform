"use client";

import { type SyntheticEvent, useId, useRef } from "react";
import { useTranslations } from "next-intl";
import { useApiErrorMessage } from "@/shared/api";
import { useShareMaterial } from "../api";
import styles from "./DocumentList.module.css";

export function ShareAction({
  documentId,
  title,
}: {
  documentId: string;
  title: string;
}) {
  const t = useTranslations("share");
  const tCommon = useTranslations("common");
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const share = useShareMaterial(documentId);
  const errorMessage = useApiErrorMessage(share.error);

  function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = new FormData(event.currentTarget).get("email");
    if (typeof email !== "string" || share.isPending) return;
    share.mutate(email, { onSuccess: () => dialog.current?.close() });
  }

  return (
    <>
      <button
        type="button"
        className={styles.actionLink}
        aria-label={t("forMaterial", { title })}
        onClick={() => dialog.current?.showModal()}
      >
        {tCommon("share")}
      </button>
      <dialog
        ref={dialog}
        className={styles.shareDialog}
        aria-labelledby={id}
        onCancel={(event) => {
          if (share.isPending) event.preventDefault();
        }}
        onClose={() => {
          form.current?.reset();
          share.reset();
        }}
      >
        <h2 id={id}>{t("forMaterial", { title })}</h2>
        <p>{t("quotaNote")}</p>
        <form ref={form} onSubmit={submit}>
          <label htmlFor={id + "-email"}>{t("emailLabel")}</label>
          <input
            id={id + "-email"}
            name="email"
            type="email"
            required
            disabled={share.isPending}
          />
          {share.isError && <p role="alert">{errorMessage}</p>}
          <div className={styles.actions}>
            <button
              type="button"
              disabled={share.isPending}
              onClick={() => dialog.current?.close()}
            >
              {tCommon("cancel")}
            </button>
            <button type="submit" disabled={share.isPending}>
              {t("grantButton")}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
