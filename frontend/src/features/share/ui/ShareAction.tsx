"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { ShareDialog } from "./ShareDialog";
import styles from "./ShareDialog.module.css";

export function ShareAction({
  documentId,
  className,
  documentTitle,
}: {
  documentId: string;
  className?: string;
  documentTitle?: string;
}) {
  const t = useTranslations("common");
  const tShare = useTranslations("share");
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        aria-label={
          documentTitle
            ? tShare("forMaterial", { title: documentTitle })
            : undefined
        }
        className={className ?? styles.actionButton}
        onClick={() => {
          setOpen(true);
        }}
      >
        {t("share")}
      </button>
      {open && (
        <ShareDialog
          documentId={documentId}
          isOpen
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </>
  );
}
