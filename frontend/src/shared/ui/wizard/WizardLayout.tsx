import type { ReactNode } from "react";
import styles from "./WizardLayout.module.css";

export function WizardColumns({
  children,
  summary,
}: {
  children: ReactNode;
  summary: ReactNode;
}) {
  return (
    <div className={styles.columns}>
      <div className={styles.content}>{children}</div>
      {summary}
    </div>
  );
}

export function WizardSummary({
  title,
  metrics,
  children,
  actions,
}: {
  title: string;
  metrics: { label: string; value: ReactNode }[];
  children?: ReactNode;
  actions: ReactNode;
}) {
  return (
    <aside className={styles.summary} aria-label={title}>
      <h2 className={styles.heading}>{title}</h2>
      <dl className={styles.metrics}>
        {metrics.map(({ label, value }) => (
          <div className={styles.metric} key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {children}
      <div className={styles.actions}>{actions}</div>
    </aside>
  );
}
