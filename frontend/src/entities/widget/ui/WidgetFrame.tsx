"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  isConnectedMessage,
  isWidgetToHost,
  type InitMessage,
  type UpdateMessage,
} from "@grasp/primitives/widget-protocol";
import styles from "./WidgetFrame.module.css";

interface WidgetFrameInputs {
  widgetId: string;
  /** Immutable, structured-cloneable data. Pass a new value when params change. */
  params: InitMessage["params"];
  mode: InitMessage["mode"];
  /** Immutable, structured-cloneable labels. Pass a new object when labels change. */
  labels: InitMessage["labels"];
  theme: InitMessage["theme"];
  locale: string;
  widgetsOrigin: string;
  title: string;
  fallback: ReactNode;
  onState?: (state: unknown) => void;
}

export type WidgetFrameProps = WidgetFrameInputs &
  ({ code: string; program?: never } | { program: string; code?: never });

const READY_TIMEOUT_MS = 5000;

type WidgetInputs = Pick<
  InitMessage,
  "params" | "labels" | "mode" | "locale" | "theme"
>;

export function WidgetFrame(props: WidgetFrameProps) {
  const identity = JSON.stringify([
    props.widgetId,
    props.code,
    props.program,
    props.widgetsOrigin,
  ]);
  return <WidgetFrameInstance key={identity} {...props} />;
}

function WidgetFrameInstance(props: WidgetFrameProps) {
  const {
    widgetId,
    params,
    mode,
    labels,
    theme,
    locale,
    widgetsOrigin,
    title,
    fallback,
  } = props;
  const frame = useRef<HTMLIFrameElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const loaded = useRef(false);
  const sentInputs = useRef<WidgetInputs | null>(null);
  const port = useRef<MessagePort | null>(null);
  const failed = useRef(false);
  const [hasError, setHasError] = useState(false);
  const [height, setHeight] = useState(240);
  const latest = useRef(props);

  useLayoutEffect(() => {
    latest.current = props;
  }, [props]);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const closePort = useCallback(() => {
    port.current?.close();
    port.current = null;
    sentInputs.current = null;
  }, []);
  const fail = useCallback(
    (message: string) => {
      if (failed.current) return;
      failed.current = true;
      clearTimer();
      closePort();
      console.error("widget.error", { widgetId, message });
      setHasError(true);
    },
    [clearTimer, closePort, widgetId]
  );

  const connect = useCallback(() => {
    const iframe = frame.current;
    if (!iframe?.contentWindow || failed.current) return;
    const target = iframe.contentWindow;
    clearTimer();
    const channel = new MessageChannel();
    port.current = channel.port1;
    channel.port1.onmessage = (event: MessageEvent<unknown>) => {
      if (
        !iframe.isConnected ||
        failed.current ||
        port.current !== channel.port1
      )
        return;
      if (!sentInputs.current) {
        if (!isConnectedMessage(event.data)) return;
        const current = latest.current;
        const message: InitMessage = {
          type: "grasp:init",
          ...(current.program === undefined
            ? { code: current.code }
            : { program: current.program }),
          params: current.params,
          mode: current.mode,
          labels: current.labels,
          theme: current.theme,
          locale: current.locale,
        };
        clearTimer();
        try {
          channel.port1.postMessage(message);
          sentInputs.current = message;
          timer.current = setTimeout(() => {
            fail("Widget ready timeout");
          }, READY_TIMEOUT_MS);
        } catch {
          fail("Widget initialization could not be sent");
        }
        return;
      }
      if (!isWidgetToHost(event.data)) return;
      const message = event.data;
      if (message.type === "grasp:ready") {
        clearTimer();
      } else if (message.type === "grasp:resize") {
        setHeight(Math.min(2000, Math.max(80, message.height)));
      } else if (message.type === "grasp:state") {
        latest.current.onState?.(message.state);
      } else {
        fail(message.message);
      }
    };
    timer.current = setTimeout(() => {
      fail("Widget connection timeout");
    }, READY_TIMEOUT_MS);
    try {
      // The exact frame-src policy restricts navigation, and the sandboxed document has an opaque origin.
      target.postMessage({ type: "grasp:connect" }, "*", [channel.port2]);
    } catch {
      channel.port2.close();
      fail("Widget connection could not be sent");
    }
  }, [clearTimer, fail]);

  // Install and clean up before iframe load events can start a connection.
  useLayoutEffect(() => {
    if (!loaded.current)
      timer.current = setTimeout(() => {
        fail("Widget load timeout");
      }, READY_TIMEOUT_MS);
    return () => {
      clearTimer();
      closePort();
    };
  }, [clearTimer, closePort, fail]);

  useEffect(() => {
    const channel = port.current;
    const previous = sentInputs.current;
    if (!channel || !previous) return;

    try {
      if (
        !Object.is(previous.params, params) ||
        previous.labels !== labels ||
        previous.mode !== mode ||
        previous.locale !== locale
      ) {
        const message: UpdateMessage = {
          type: "grasp:update",
          params,
          mode,
          labels,
          locale,
        };
        channel.postMessage(message);
      }
      if (previous.theme !== theme)
        channel.postMessage({ type: "grasp:theme", theme });
      sentInputs.current = { params, mode, labels, locale, theme };
    } catch {
      fail("Widget update could not be sent");
    }
  }, [params, mode, labels, locale, theme, fail]);

  if (hasError) return <>{fallback}</>;

  return (
    <iframe
      ref={frame}
      src={`${widgetsOrigin.replace(/\/$/, "")}/host.html`}
      sandbox="allow-scripts"
      referrerPolicy="no-referrer"
      title={title}
      className={styles.frame}
      style={{ height }}
      onLoad={() => {
        if (loaded.current) {
          fail("Widget navigated");
          return;
        }
        loaded.current = true;
        connect();
      }}
    />
  );
}
