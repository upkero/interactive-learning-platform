"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useQuota } from "@/entities/user";
import { useApiErrorMessage } from "@/shared/api";
import styles from "./QuotaCard.module.css";

export function QuotaCard() {
  const t = useTranslations("materials");
  const tCommon = useTranslations("common");
  const format = useFormatter();
  const quota = useQuota();
  const message = useApiErrorMessage(quota.error);

  if (quota.isPending) {
    return (
      <p className={styles.card} role="status">
        {tCommon("loading")}
      </p>
    );
  }

  if (quota.isError) {
    return (
      <div className={styles.card}>
        <span role="alert">{message}</span>
        <button
          type="button"
          className={styles.retry}
          onClick={() => void quota.refetch()}
        >
          {tCommon("retry")}
        </button>
      </div>
    );
  }

  const { available, period_end: periodEnd } = quota.data;
  const resetDate = format.dateTime(new Date(periodEnd), {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "UTC",
  });

  return (
    <p className={styles.card} role="status">
      <strong className={styles.remaining} data-available={available}>
        {available <= 0
          ? t("quotaExhausted")
          : t("quotaRemaining", { count: available })}
      </strong>
      <time dateTime={periodEnd}>
        {t("quotaPeriodEnd", { date: resetDate })}
      </time>
    </p>
  );
}
