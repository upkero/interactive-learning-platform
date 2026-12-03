"use client";

import { useEffect, useRef, useState } from "react";
import { apiOrigin } from "@/shared/config/env";

export type StreamConnectionStatus =
  "idle" | "connecting" | "open" | "reconnecting" | "closed";

export interface SseEventMessage<T = unknown> {
  id?: string;
  event: string;
  data: T;
}

export interface UseEventStreamOptions<T = unknown> {
  url: string | null;
  enabled?: boolean;
  eventTypes?: readonly string[];
  parse: (message: SseEventMessage) => SseEventMessage<T> | null;
  isFinal?: (message: SseEventMessage<T>) => boolean;
  onEvent?: (message: SseEventMessage<T>) => void;
  maxBackoffMs?: number;
  maxReconnectAttempts?: number;
  initialBackoffMs?: number;
}

const contractEvents = [
  "stage",
  "part_status",
  "part_ready",
  "document_done",
  "error",
];

export function useEventStream<T = unknown>({
  url,
  enabled = true,
  eventTypes = contractEvents,
  parse,
  isFinal,
  onEvent,
  maxBackoffMs = 30_000,
  maxReconnectAttempts = Infinity,
  initialBackoffMs = 1_000,
}: UseEventStreamOptions<T>) {
  const [status, setStatus] = useState<StreamConnectionStatus>("idle");
  const [lastEventId, setLastEventId] = useState<string | null>(null);
  const [failures, setFailures] = useState(0);
  const retryRef = useRef<(() => void) | null>(null);
  const callbacks = useRef({ onEvent, isFinal, parse });
  callbacks.current = { onEvent, isFinal, parse };
  // Compare event names by value so inline arrays don't restart an active stream.
  const eventNames = eventTypes.join(",");

  useEffect(() => {
    setLastEventId(null);
    setFailures(0);
    if (!url || !enabled) {
      setStatus("idle");
      return;
    }
    const target = new URL(url, apiOrigin || window.location.origin);
    let source: EventSource | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cursor: string | undefined;
    let attempts = 0;
    setStatus("connecting");

    function connect() {
      if (cursor) target.searchParams.set("last_event_id", cursor);
      const eventUrl = target.pathname + target.search;
      const stream =
        target.origin === window.location.origin
          ? new EventSource(eventUrl)
          : new EventSource(target.href, { withCredentials: true });
      source = stream;
      stream.onopen = () => {
        if (source !== stream) return;
        attempts = 0;
        setFailures(0);
        setStatus("open");
      };
      for (const event of eventNames.split(",").filter(Boolean)) {
        stream.addEventListener(event, (raw) => {
          // A transport failure also dispatches "error", but carries no SSE payload.
          if (source !== stream || !(raw instanceof MessageEvent)) return;
          let data: unknown;
          try {
            data = JSON.parse(String(raw.data));
          } catch {
            return;
          }
          const message = callbacks.current.parse({
            event,
            data,
            id: raw.lastEventId || undefined,
          });
          if (!message) return;
          if (message.id) {
            cursor = message.id;
            setLastEventId(cursor);
          }
          callbacks.current.onEvent?.(message);
          if (
            callbacks.current.isFinal?.(message) ??
            message.event === "document_done"
          ) {
            stream.close();
            source = undefined;
            setStatus("closed");
          }
        });
      }
      stream.onerror = (error) => {
        if (source !== stream || error instanceof MessageEvent) return;
        stream.close();
        source = undefined;
        const delay = Math.min(maxBackoffMs, initialBackoffMs * 2 ** attempts);
        attempts += 1;
        setFailures(attempts);
        if (attempts >= maxReconnectAttempts) {
          setStatus("closed");
          return;
        }
        setStatus("reconnecting");
        timer = setTimeout(
          connect,
          Math.min(maxBackoffMs, delay * (0.8 + Math.random() * 0.4))
        );
      };
    }

    retryRef.current = () => {
      clearTimeout(timer);
      source?.close();
      source = undefined;
      attempts = 0;
      setFailures(0);
      setStatus("connecting");
      connect();
    };

    connect();
    return () => {
      retryRef.current = null;
      clearTimeout(timer);
      source?.close();
      source = undefined;
    };
  }, [
    url,
    enabled,
    eventNames,
    initialBackoffMs,
    maxBackoffMs,
    maxReconnectAttempts,
  ]);

  return {
    status,
    lastEventId,
    failures,
    reconnect: () => {
      retryRef.current?.();
    },
  };
}
