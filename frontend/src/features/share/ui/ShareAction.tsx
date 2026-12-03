"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { ShareDialog } from "./ShareDialog";
import styles from "./ShareDialog.module.css";

export function ShareAction({
  documentId,
  className,
}: {
  documentId: string;
  className?: string;
}) {
  const t = useTranslations("common");
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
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
