"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations, useLocale } from "next-intl";
import type { CodeWidget } from "@/entities/widget";
import styles from "./WidgetFrame.module.css";

interface WidgetFrameProps {
  widget: CodeWidget;
  title: string;
}

// Extended type for code widget with runtime properties from backend
interface ExtendedCodeWidget extends CodeWidget {
  mode?: "watch" | "steps" | "predict";
  params?: Record<string, unknown>;
}

export function WidgetFrame({ widget, title }: WidgetFrameProps) {
  const t = useTranslations("viewer");
  const locale = useLocale();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [isReady, setIsReady] = useState(false);
  const [hasError, setHasError] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const loadedCodeFrame = useRef<HTMLIFrameElement>(null);

  const extWidget = widget as ExtendedCodeWidget;

  useEffect(() => {
    const iframe = iframeRef.current;
    if (!iframe) return;

    const handleMessage = (event: MessageEvent) => {
      // Only accept messages from our iframe with origin 'null' (sandboxed)
      if (event.source !== iframe.contentWindow || event.origin !== "null")
        return;

      const data = event.data as Record<string, unknown> | undefined;
      if (data?.type === "grasp:ready") {
        setIsLoading(false);
        setIsReady(true);
      } else if (data?.type === "grasp:error") {
        setIsLoading(false);
        setHasError(true);
      } else if (
        data?.type === "grasp:resize" &&
        typeof data.height === "number" &&
        Number.isFinite(data.height)
      ) {
        const height = Math.max(200, Math.min(data.height, 2000));
        iframe.style.height = String(height) + "px";
      }
    };

    window.addEventListener("message", handleMessage);

    const initializeCodeFrame = () => {
      if (!extWidget.compiled_js) {
        setIsLoading(false);
        setHasError(true);
        return;
      }
      const { dataset } = document.documentElement;
      iframe.contentWindow?.postMessage(
        {
          type: "grasp:init",
          code: extWidget.compiled_js,
          mode: extWidget.mode ?? "steps",
          params: extWidget.params ?? {},
          labels: extWidget.labels ?? {},
          theme: dataset.theme === "dark" ? "dark" : "light",
          locale,
        },
        "*"
      );
    };

    const handleLoad = (event: Event) => {
      const target = event.currentTarget as HTMLIFrameElement;
      loadedCodeFrame.current = target;
      initializeCodeFrame();

      // Fallback timeout
      setTimeout(() => {
        if (!isReady && !hasError) {
          setHasError(true);
        }
      }, 10_000);
    };

    iframe.onload = handleLoad;

    return () => {
      window.removeEventListener("message", handleMessage);
    };
  }, [
    extWidget.compiled_js,
    extWidget.mode,
    extWidget.params,
    extWidget.labels,
    locale,
    isReady,
    hasError,
  ]);

  const handleRetry = () => {
    setIsLoading(true);
    setIsReady(false);
    setHasError(false);
    loadedCodeFrame.current = null;
    if (iframeRef.current) {
      iframeRef.current.src = iframeRef.current.src;
    }
  };

  if (hasError || !extWidget.compiled_js) {
    return (
      <figure
        className={styles.figure}
        role="alert"
        aria-label={t("widgetError")}
      >
        <div className={styles.error}>
          <p>{t("widgetError")}</p>
          <button
            type="button"
            className={styles.retryBtn}
            onClick={handleRetry}
          >
            {t("retry")}
          </button>
        </div>
        <figcaption className={styles.caption}>
          <span className={styles.title}>{title}</span>
          <p>{t("widgetFallback")}</p>
        </figcaption>
      </figure>
    );
  }

  const widgetHostBase =
    process.env.NEXT_PUBLIC_WIDGET_HOST_URL || "http://localhost:3001";
  const widgetUrl = new URL("/host.html", widgetHostBase);

  return (
    <figure className={styles.figure} role="application" aria-label={title}>
      <iframe
        ref={iframeRef}
        key={`code-${extWidget.widget_id || "widget"}`}
        src={widgetUrl.toString()}
        sandbox="allow-scripts"
        className={
          isLoading ? `${styles.iframe} ${styles.iframeLoading}` : styles.iframe
        }
        title={title}
        aria-label={title}
        aria-hidden={isLoading || undefined}
        onLoad={(event) => {
          loadedCodeFrame.current = event.currentTarget;
        }}
      />
      {isLoading && (
        <div
          className={styles.loadingOverlay}
          role="status"
          aria-label={t("widgetLoading")}
        >
          <div className={styles.spinner} aria-hidden="true" />
        </div>
      )}
      <figcaption className={styles.caption}>
        <span className={styles.title}>{title}</span>
      </figcaption>
    </figure>
  );
}
