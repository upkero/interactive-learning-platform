"use client";

import { useEffect, useReducer, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { useEventStream } from "@/shared/lib/sse/useEventStream";
import {
  isFinalEvent,
  parseSseEvent,
  useDocument,
  DOCUMENT_QUERY_KEY,
} from "@/entities/document";
import { qk } from "@/shared/api";
import {
  initializeProgressState,
  progressReducer,
  progressActions,
} from "./model";

const partStatus = z.enum([
  "queued",
  "main_pass",
  "resolving",
  "assembling",
  "published",
  "failed",
]);

export function useProgressState(documentId: string) {
  const queryClient = useQueryClient();
  const documentQuery = useDocument(documentId);
  const document = documentQuery.data;
  const [state, dispatch] = useReducer(
    progressReducer,
    document ?? { parts: [], status: "generating" },
    initializeProgressState
  );
  const hydrated = useRef(!!document);
  useEffect(() => {
    if (document && !hydrated.current) {
      hydrated.current = true;
      dispatch(progressActions.hydrate(document));
    }
  }, [document]);

  const {
    status: sseStatus,
    failures,
    reconnect,
  } = useEventStream({
    url: `/api/v1/documents/${documentId}/events`,
    enabled:
      document?.status === "generating" &&
      !state.hasRedirected &&
      !state.errorCode,
    maxReconnectAttempts: 5,
    isFinal: isFinalEvent,
    onEvent: (messageEvent) => {
      const parsed = parseSseEvent(messageEvent);
      if (!parsed) return;
      const { id, event, data } = parsed;
      const { ts, message, part_id, stage, error_code, key_terms } = data;
      const timestamp = Date.parse(ts);
      const eventId = id ?? `${event}:${String(timestamp)}`;

      for (const term of key_terms ?? []) {
        dispatch(progressActions.keyTerm(eventId, timestamp, term, ""));
      }

      if (event === "error" && part_id) {
        // Widget fallback and part failure share the same event shape.
        void documentQuery.refetch().then(({ data: updatedDocument }) => {
          const failedPart = updatedDocument?.parts.find(
            (part) => part.id === part_id && part.status === "failed"
          );
          if (failedPart) {
            dispatch(
              progressActions.partStatus(`${eventId}:status`, timestamp, {
                ...failedPart,
                error_code,
              })
            );
          }
        });
        dispatch(progressActions.stageEvent(eventId, timestamp, message));
      } else if (
        event === "stage" ||
        event === "part_status" ||
        event === "part_ready"
      ) {
        const part =
          state.parts.find((entry) => entry.id === part_id) ??
          document?.parts.find((entry) => entry.id === part_id);
        const status = partStatus.safeParse(
          event === "part_ready" ? "published" : stage
        );
        if (part && status.success) {
          dispatch(
            progressActions.partStatus(eventId, timestamp, {
              id: part.id,
              index: part.index,
              title: part.title,
              status: status.data,
              error_code,
            })
          );
        }
        if (message)
          dispatch(progressActions.stageEvent(eventId, timestamp, message));
      } else if (event === "document_done" || event === "error") {
        dispatch(
          event === "document_done"
            ? progressActions.documentDone(eventId, timestamp)
            : progressActions.fatalError(
                eventId,
                timestamp,
                error_code ?? "unknown_error"
              )
        );
        void queryClient.invalidateQueries({
          queryKey: DOCUMENT_QUERY_KEY(documentId),
        });
        void queryClient.invalidateQueries({ queryKey: qk.materialsPrefix });
      }
    },
  });
  return {
    state,
    sseStatus,
    connectionLost: failures >= 5,
    reconnect,
    documentQuery,
  };
}
