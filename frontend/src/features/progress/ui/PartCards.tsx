"use client";

import { useTranslations } from "next-intl";
import { Link } from "@/shared/i18n/navigation";
import { PartCover } from "@/shared/ui";
import type { PartInfo, PartStatus } from "../model";
import styles from "./PartCards.module.css";

const statusKeys = {
  queued: "partStatus.queued",
  main_pass: "partStatus.mainPass",
  resolving: "partStatus.resolving",
  assembling: "partStatus.assembling",
  published: "partStatus.published",
  failed: "partStatus.failed",
} as const satisfies Record<PartStatus, string>;

export function isActivePart(status: PartStatus) {
  return (
    status === "main_pass" || status === "resolving" || status === "assembling"
  );
}

export function usePartStatusLabel() {
  const t = useTranslations("progress");
  return (status: PartStatus) => t(statusKeys[status]);
}

export function PartCards({
  parts,
  startIndex = 0,
}: {
  parts: PartInfo[];
  startIndex?: number;
}) {
  const t = useTranslations("progress");
  const tErrors = useTranslations("errors");
  const statusLabel = usePartStatusLabel();

  if (parts.length === 0) {
    return (
      <p className={styles.emptyParts} role="status">
        {t("waitingForParts")}
      </p>
    );
  }

  return (
    <ul className={styles.partsList} role="list">
      {[...parts]
        .sort((a, b) => a.index - b.index)
        .map((part) => (
          <li
            key={part.id}
            className={styles.partCard}
            data-status={part.status}
            data-active={isActivePart(part.status) || undefined}
          >
            <div className={styles.cover}>
              <PartCover index={part.index - startIndex} />
            </div>
            <div className={styles.partBody}>
              <h3 className={styles.partTitle}>{part.title}</h3>
              <span key={part.status} className={styles.partStatus}>
                {statusLabel(part.status)}
              </span>
              {part.status === "failed" && (
                <div className={styles.partError} role="alert">
                  {part.errorCode && tErrors.has(part.errorCode) && (
                    <p>{tErrors(part.errorCode)}</p>
                  )}
                  <p>{t("partFailedHint")}</p>
                </div>
              )}
            </div>
            {part.status === "published" && (
              <Link href={`/parts/${part.id}`} className={styles.openButton}>
                {t("openMaterialButton")} <span aria-hidden="true">→</span>
              </Link>
            )}
          </li>
        ))}
    </ul>
  );
}
