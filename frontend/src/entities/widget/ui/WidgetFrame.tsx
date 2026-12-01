"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { isWidgetToHost, type InitMessage } from "@grasp/primitives/widget-protocol";

export interface WidgetFrameProps {
  widgetId: string;
  code: string;
  params: unknown;
  mode: InitMessage["mode"];
  labels: InitMessage["labels"];
  theme: InitMessage["theme"];
  locale: string;
  widgetsOrigin: string;
  title: string;
  fallback: ReactNode;
  onState?: (state: unknown) => void;
}

const READY_TIMEOUT_MS = 5000;

export function WidgetFrame(props: WidgetFrameProps) {
  const { widgetId, code, params, mode, labels, theme, locale, widgetsOrigin, title, fallback, onState } = props;
  const frame = useRef<HTMLIFrameElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const loaded = useRef(false);
  const failed = useRef(false);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [height, setHeight] = useState(240);
  const latest = useRef(props);
  latest.current = props;

  const clearTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const sendInit = useCallback(() => {
    const target = frame.current?.contentWindow;
    if (!target || failed.current) return;
    const current = latest.current;
    const message: InitMessage = {
      type: "grasp:init", code: current.code, params: current.params, mode: current.mode,
      labels: current.labels, theme: current.theme, locale: current.locale,
    };
    clearTimer();
    setStatus("loading");
    target.postMessage(message, "*");
    timer.current = setTimeout(() => {
      failed.current = true;
      setStatus("error");
      console.error("widget.error", { widgetId: latest.current.widgetId, message: "Widget ready timeout" });
    }, READY_TIMEOUT_MS);
  }, [clearTimer]);

  useEffect(() => {
    const onMessage = (event: MessageEvent<unknown>) => {
      if (!loaded.current || failed.current || event.source !== frame.current?.contentWindow || !isWidgetToHost(event.data)) return;
      const message = event.data;
      if (message.type === "grasp:ready") {
        clearTimer();
        setStatus("ready");
      } else if (message.type === "grasp:resize") {
        setHeight(Math.min(2000, Math.max(80, message.height)));
      } else if (message.type === "grasp:state") {
        latest.current.onState?.(message.state);
      } else if (message.type === "grasp:error") {
        clearTimer();
        failed.current = true;
        console.error("widget.error", { widgetId: latest.current.widgetId, message: message.message });
        setStatus("error");
      }
    };
    window.addEventListener("message", onMessage);
    return () => { window.removeEventListener("message", onMessage); clearTimer(); };
  }, [clearTimer]);

  // Reinitialize for content changes, but never reload the iframe for a theme change.
  const previous = useRef({ code, params, mode, labels, locale, theme });
  useEffect(() => {
    const old = previous.current;
    previous.current = { code, params, mode, labels, locale, theme };
    if (!loaded.current || failed.current) return;
    if (old.code !== code || old.params !== params || old.mode !== mode || old.labels !== labels || old.locale !== locale) {
      sendInit();
    } else if (old.theme !== theme) {
      frame.current?.contentWindow?.postMessage({ type: "grasp:theme", theme }, "*");
    }
  }, [code, params, mode, labels, locale, theme, sendInit]);

  if (status === "error") return <>{fallback}</>;

  return <iframe
    ref={frame}
    src={`${widgetsOrigin.replace(/\/$/, "")}/host.html`}
    sandbox="allow-scripts"
    referrerPolicy="no-referrer"
    title={title}
    style={{ display: "block", border: 0, width: "100%", height }}
    onLoad={() => { loaded.current = true; sendInit(); }}
  />;
}
