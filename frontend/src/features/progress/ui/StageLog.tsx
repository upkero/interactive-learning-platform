"use client";

import { useLocale, useTranslations } from "next-intl";
import styles from "./StageLog.module.css";

interface StageLogEntry {
  eventId: string;
  timestamp: number;
  text: string;
}

export function StageLog({ entries }: { entries: StageLogEntry[] }) {
  const t = useTranslations("progress");
  const locale = useLocale();

  return (
    <>
      {entries.length === 0 && (
        <p className={styles.emptyStage}>{t("waitingForStages")}</p>
      )}
      <div
        className={styles.stageLog}
        role="log"
        aria-live="polite"
        aria-relevant="additions text"
        aria-label={t("stageLogTitle")}
        tabIndex={entries.length > 0 ? 0 : undefined}
      >
        <ul className={styles.stageList} role="list">
        {entries.map((entry) => (
          <li key={entry.eventId} className={styles.stageItem}>
            <time
              className={styles.stageTime}
              dateTime={new Date(entry.timestamp).toISOString()}
            >
              {new Date(entry.timestamp).toLocaleTimeString(locale, {
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit",
              })}
            </time>
            <span className={styles.stageText}>{entry.text}</span>
          </li>
        ))}
        </ul>
      </div>
    </>
  );
}
