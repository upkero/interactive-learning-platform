import type { ReactNode } from "react";
import { getTranslations } from "next-intl/server";
import styles from "./GenerationWizard.module.css";

const steps = ["upload", "topics", "questions", "progress"] as const;

export async function GenerationWizard({
  locale,
  current,
  title,
  children,
}: {
  locale: string;
  current: "topics" | "questions" | "progress";
  title: string;
  children: ReactNode;
}) {
  const t = await getTranslations({ locale, namespace: "wizard" });
  const currentIndex = steps.indexOf(current);

  return (
    <section className={styles.wizard} data-generation-wizard>
      <nav aria-label={t("stepsLabel")}>
        <ol className={styles.steps}>
          {steps.map((step, index) => (
            <li
              key={step}
              className={styles.step}
              aria-current={step === current ? "step" : undefined}
              data-complete={index < currentIndex || undefined}
            >
              <span>{t(step)}</span>
              {index < steps.length - 1 && <span aria-hidden="true">→</span>}
            </li>
          ))}
        </ol>
      </nav>
      <header className={styles.header}>
        <h1>{title}</h1>
      </header>
      {children}
    </section>
  );
}
