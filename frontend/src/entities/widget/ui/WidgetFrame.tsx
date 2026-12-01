"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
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

// A canonical JSON representation lets ordinary reconstructed data preserve widget state.
// Unsupported values use reference equality and therefore are not silently conflated.
function jsonKey(value: unknown): string | undefined {
  const active = new Set<object>();
  function encode(item: unknown): string | undefined {
    if (item === null || typeof item === "string" || typeof item === "boolean") return JSON.stringify(item);
    if (typeof item === "number") return Number.isFinite(item) ? JSON.stringify(item) : undefined;
    if (typeof item !== "object" || active.has(item)) return undefined;
    if (!Array.isArray(item) && Object.getPrototypeOf(item) !== Object.prototype && Object.getPrototypeOf(item) !== null) return undefined;
    active.add(item);
    const keys = Object.keys(item);
    if (Array.isArray(item) && (keys.length !== item.length || keys.some((key, index) => key !== String(index)))) {
      active.delete(item);
      return undefined;
    }
    const parts: string[] = [];
    for (const key of Array.isArray(item) ? keys : keys.sort()) {
      const descriptor = Object.getOwnPropertyDescriptor(item, key);
      if (!descriptor || !("value" in descriptor)) { active.delete(item); return undefined; }
      const encoded = encode(descriptor.value);
      if (encoded === undefined) { active.delete(item); return undefined; }
      parts.push(Array.isArray(item) ? encoded : `${JSON.stringify(key)}:${encoded}`);
    }
    active.delete(item);
    return Array.isArray(item) ? `[${parts.join(",")}]` : `{${parts.join(",")}}`;
  }
  return encode(value);
}

let frameSequence = 0;

export function WidgetFrame(props: WidgetFrameProps) {
  // New content gets a fresh browsing context; no init is sent to an existing one.
  const paramsKey = jsonKey(props.params) ?? props.params;
  const labelsKey = jsonKey(props.labels) ?? props.labels;
  const instance = useMemo(() => ++frameSequence, [
    props.widgetId, props.code, paramsKey, props.mode, labelsKey, props.locale, props.widgetsOrigin,
  ]);
  return <WidgetFrameInstance key={instance} {...props} />;
}

function WidgetFrameInstance(props: WidgetFrameProps) {
  const { theme, widgetsOrigin, title, fallback } = props;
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

  const previousTheme = useRef(theme);
  useEffect(() => {
    if (loaded.current && !failed.current && previousTheme.current !== theme) {
      frame.current?.contentWindow?.postMessage({ type: "grasp:theme", theme }, "*");
    }
    previousTheme.current = theme;
  }, [theme]);

  if (status === "error") return <>{fallback}</>;

  return <iframe
    ref={frame}
    src={`${widgetsOrigin.replace(/\/$/, "")}/host.html`}
    sandbox="allow-scripts"
    referrerPolicy="no-referrer"
    title={title}
    style={{ display: "block", border: 0, width: "100%", height }}
    onLoad={() => {
      if (loaded.current) {
        failed.current = true;
        clearTimer();
        setStatus("error");
        return;
      }
      loaded.current = true;
      sendInit();
    }}
  />;
}
