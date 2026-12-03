"use client";

import { useId, type ComponentType } from "react";
import { useLocale } from "next-intl";
import { ErrorBoundary } from "react-error-boundary";
import { getPrimitive } from "@grasp/primitives/registry";
import { MODES, type PrimitiveProps } from "@grasp/primitives/core";
import en from "@grasp/primitives/i18n/en.json";
import ru from "@grasp/primitives/i18n/ru.json";
import { WidgetPending } from "./WidgetPending";
import { WidgetFallback } from "./WidgetFallback";
import { CodeWidgetFrame } from "./CodeWidgetFrame";
import type { ConfigWidget, Widget } from "../model";
import type { ImageOut } from "@/entities/part";
import styles from "./WidgetBlock.module.css";

interface WidgetBlockProps {
  widget: Widget;
  images: Record<string, ImageOut>;
  renderActions?: (widgetId: string, partId: string) => React.ReactNode;
  partId: string;
}

function ConfigWidgetRenderer({
  widget,
  fallback,
}: {
  widget: ConfigWidget;
  fallback: React.ReactNode;
}) {
  const locale = useLocale();
  const definition = getPrimitive(widget.primitive_id);
  const mode = MODES.find((candidate) => candidate === widget.mode);
  if (!definition || !mode || !definition.modes.includes(mode)) {
    return fallback;
  }
  const parsed = definition.paramsSchema.safeParse(widget.params);
  if (!parsed.success) return fallback;

  const Component: ComponentType<PrimitiveProps<unknown>> =
    definition.component;
  const params: unknown = parsed.data;
  return (
    <ErrorBoundary fallback={fallback} resetKeys={[widget]}>
      <Component
        params={params}
        mode={mode}
        labels={locale === "ru" ? ru : en}
      />
    </ErrorBoundary>
  );
}

export function WidgetBlock({
  widget,
  images,
  renderActions,
  partId,
}: WidgetBlockProps) {
  const titleId = useId();
  const fallback = (
    <WidgetFallback
      fallback={"fallback" in widget ? widget.fallback : undefined}
      images={images}
      title={widget.title}
    />
  );

  let content = fallback;
  if (widget.status === "pending") {
    content = <WidgetPending title={widget.title} />;
  } else if (widget.status === "ready") {
    content =
      widget.kind === "config" ? (
        <ConfigWidgetRenderer widget={widget} fallback={fallback} />
      ) : (
        <CodeWidgetFrame widget={widget} fallback={fallback} />
      );
  }

  return (
    <figure className={styles.figure} aria-labelledby={titleId}>
      <figcaption className={styles.caption}>
        <div className={styles.captionRow}>
          <span id={titleId} className={styles.title}>
            {widget.title}
          </span>
          {widget.status === "ready" &&
            renderActions?.(widget.widget_id, partId)}
        </div>
      </figcaption>
      <div className={styles.content}>{content}</div>
    </figure>
  );
}
