"use client";

import { useTranslations } from "next-intl";
import { PartImage } from "@/entities/part";
import type { ImageFallback, TextFallback } from "@/entities/widget";
import type { ImageOut } from "@/entities/part";
import styles from "./WidgetFallback.module.css";

interface WidgetFallbackProps {
  fallback?: ImageFallback | TextFallback;
  images: Record<string, ImageOut>;
  title: string;
}

export function WidgetFallback({
  fallback,
  images,
  title,
}: WidgetFallbackProps) {
  const t = useTranslations("viewer");

  if (fallback?.type === "image") {
    const image =
      Object.values(images).find(
        ({ image_id }) => image_id === fallback.image_id
      ) ??
      (Object.hasOwn(images, fallback.image_id)
        ? images[fallback.image_id]
        : undefined);
    const url = fallback.url ?? image?.url;
    if (url) {
      return (
        <div className={styles.figure}>
          <PartImage
            image={{
              image_id: image?.image_id ?? fallback.image_id,
              url,
              caption: image?.caption ?? title,
            }}
          />
          <p className={styles.caption}>{t("widgetFallback")}</p>
        </div>
      );
    }
  }

  if (fallback?.type === "text") {
    return (
      <figure className={styles.figure} role="note" aria-label={title}>
        <div className={styles.textFallback}>
          <p>{fallback.text}</p>
        </div>
        <figcaption className={styles.caption}>
          <span className={styles.title}>{title}</span>
          <p>{t("widgetFallback")}</p>
        </figcaption>
      </figure>
    );
  }

  return (
    <figure className={styles.figure} role="note" aria-label={title}>
      <figcaption className={styles.caption}>
        <span className={styles.title}>{title}</span>
        <p>{t("widgetFallback")}</p>
      </figcaption>
    </figure>
  );
}
