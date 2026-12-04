"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useTranslations } from "next-intl";
import { Button } from "@grasp/primitives/ui";
import type { WidgetScreen } from "../model/widget-program";
import { requestWidgetScreen } from "../model/widget-worker-jobs";
import styles from "./WidgetProgramPreview.module.css";

export function WidgetProgramPreview({
  program,
  title,
  fallback,
}: {
  program: string;
  title: string;
  fallback: ReactNode;
}) {
  const t = useTranslations("common");
  const [index, setIndex] = useState(0);
  const [result, setResult] = useState<{
    index: number;
    screen: WidgetScreen | null;
  }>();

  useEffect(
    () =>
      requestWidgetScreen({ program, screen: index }, (screen) => {
        setResult({ index, screen });
      }),
    [program, index]
  );

  if (result?.index !== index) return <p role="status">{t("loading")}</p>;
  if (!result.screen) return fallback;

  return (
    <section aria-label={title}>
      {result.screen.text.map((line, position) => (
        <p key={position}>{line}</p>
      ))}
      <div className={styles.actions}>
        {result.screen.actions.map(({ label, to }, position) => (
          <Button
            key={position}
            label={label}
            onClick={() => {
              setIndex(to);
            }}
          />
        ))}
      </div>
    </section>
  );
}
