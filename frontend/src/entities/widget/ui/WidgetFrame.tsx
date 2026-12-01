"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { isConnectedMessage, isWidgetToHost, type InitMessage } from "@grasp/primitives/widget-protocol";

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
  // Code and origin changes require a fresh browsing context.
  const instance = useMemo(() => ++frameSequence, [
    props.widgetId, props.code, props.widgetsOrigin,
  ]);
  return <WidgetFrameInstance key={instance} {...props} />;
}

function WidgetFrameInstance(props: WidgetFrameProps) {
  const { theme, widgetsOrigin, title, fallback } = props;
  const frame = useRef<HTMLIFrameElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const loaded = useRef(false);
  const connected = useRef(false);
  const port = useRef<MessagePort | null>(null);
  const failed = useRef(false);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [height, setHeight] = useState(240);
  const latest = useRef(props);
  latest.current = props;

  const clearTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const closePort = useCallback(() => {
    port.current?.close();
    port.current = null;
  }, []);
  const fail = useCallback((message: string) => {
    if (failed.current) return;
    failed.current = true;
    clearTimer();
    closePort();
    console.error("widget.error", { widgetId: latest.current.widgetId, message });
    setStatus("error");
  }, [clearTimer, closePort]);

  const connect = useCallback(() => {
    const target = frame.current?.contentWindow;
    if (!target || failed.current) return;
    clearTimer();
    const channel = new MessageChannel();
    port.current = channel.port1;
    channel.port1.onmessage = (event: MessageEvent<unknown>) => {
      if (failed.current || port.current !== channel.port1) return;
      if (!connected.current) {
        if (!isConnectedMessage(event.data)) return;
        connected.current = true;
        const current = latest.current;
        const message: InitMessage = {
          type: "grasp:init", code: current.code, params: current.params, mode: current.mode,
          labels: current.labels, theme: current.theme, locale: current.locale,
        };
        clearTimer();
        try {
          channel.port1.postMessage(message);
          timer.current = setTimeout(() => fail("Widget ready timeout"), READY_TIMEOUT_MS);
        } catch {
          fail("Widget initialization could not be sent");
        }
        return;
      }
      if (!isWidgetToHost(event.data)) return;
      const message = event.data;
      if (message.type === "grasp:ready") {
        clearTimer();
        setStatus("ready");
      } else if (message.type === "grasp:resize") {
        setHeight(Math.min(2000, Math.max(80, message.height)));
      } else if (message.type === "grasp:state") {
        latest.current.onState?.(message.state);
      } else if (message.type === "grasp:error") {
        fail(message.message);
      }
    };
    timer.current = setTimeout(() => fail("Widget connection timeout"), READY_TIMEOUT_MS);
    target.postMessage({ type: "grasp:connect" }, "*", [channel.port2]);
  }, [clearTimer, fail]);

  useEffect(() => {
    if (!loaded.current) timer.current = setTimeout(() => fail("Widget load timeout"), READY_TIMEOUT_MS);
    return () => { clearTimer(); closePort(); };
  }, [clearTimer, closePort, fail]);

  const paramsKey = jsonKey(props.params) ?? props.params;
  const labelsKey = jsonKey(props.labels) ?? props.labels;
  const previousData = useRef({ paramsKey, labelsKey, mode: props.mode, locale: props.locale });
  useEffect(() => {
    const old = previousData.current;
    previousData.current = { paramsKey, labelsKey, mode: props.mode, locale: props.locale };
    if (!connected.current || failed.current ||
        (old.paramsKey === paramsKey && old.labelsKey === labelsKey && old.mode === props.mode && old.locale === props.locale)) return;
    try {
      port.current?.postMessage({ type: "grasp:update", params: props.params, mode: props.mode, labels: props.labels, locale: props.locale });
    } catch {
      fail("Widget update could not be sent");
    }
  }, [paramsKey, labelsKey, props.mode, props.locale, fail]);

  const previousTheme = useRef(theme);
  useEffect(() => {
    if (connected.current && !failed.current && previousTheme.current !== theme) {
      port.current?.postMessage({ type: "grasp:theme", theme });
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
        fail("Widget navigated");
        return;
      }
      loaded.current = true;
      connect();
    }}
  />;
}
