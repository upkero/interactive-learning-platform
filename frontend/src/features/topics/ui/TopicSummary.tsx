"use client";

import type { ReactNode } from "react";
import { useTranslations } from "next-intl";
import { PlanPreview, WizardSummary } from "@/shared/ui";
import type { PlanResponse } from "../api";
import styles from "./TopicSummary.module.css";

export function TopicSummary({
  plan,
  planLoading,
  planError,
  selectedCount,
  quotaAvailable,
  quotaReset,
  quotaConflict,
  onRetry,
  actions,
}: {
  plan?: PlanResponse;
  planLoading: boolean;
  planError: string | null;
  selectedCount: number;
  quotaAvailable?: number;
  quotaReset: string | null;
  quotaConflict: boolean;
  onRetry: () => void;
  actions: ReactNode;
}) {
  const t = useTranslations("topics");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");
  const isOverQuota = !!plan && plan.cost > plan.available;
  const quotaMessage = isOverQuota
    ? t("quotaWarning")
    : quotaConflict
      ? tErrors("quota_exceeded")
      : null;

  return (
    <WizardSummary
      title={t("summaryTitle")}
      metrics={[
        { label: t("selectedLabel"), value: selectedCount },
        { label: t("costLabel"), value: plan?.cost ?? "—" },
        {
          label: t("quotaLabel"),
          value: plan?.available ?? quotaAvailable ?? "—",
        },
      ]}
      actions={actions}
    >
      {quotaMessage && (
        <p className={styles.error} role="alert">
          {quotaMessage}
        </p>
      )}
      {quotaReset && <p className={styles.status}>{quotaReset}</p>}
      <div role="status" className={styles.status}>
        {planLoading
          ? t("planUpdating")
          : selectedCount === 0
            ? t("selectForPreview")
            : null}
      </div>
      {planError && (
        <div className={styles.errorState}>
          <p className={styles.error} role="alert">
            {planError}
          </p>
          <button type="button" className={styles.retry} onClick={onRetry}>
            {tCommon("retry")}
          </button>
        </div>
      )}
      <PlanPreview title={t("planPreviewTitle")} parts={plan?.parts} />
    </WizardSummary>
  );
}
