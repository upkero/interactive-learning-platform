"use client";

import { useEffect, useReducer } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { useEventStream } from "@/shared/lib/sse/useEventStream";
import {
  isFinalEvent,
  parseSseEvent,
  documentQuery,
  DOCUMENT_QUERY_KEY,
} from "@/entities/document";
import { apiOrigin } from "@/shared/config/env";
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
  const documentResult = useQuery({
    ...documentQuery(documentId),
    refetchInterval: (query) =>
      query.state.data?.status === "generating" ? 5_000 : false,
  });
  const document = documentResult.data;
  const [state, dispatch] = useReducer(
    progressReducer,
    document ?? { parts: [], status: "generating" },
    initializeProgressState
  );
  useEffect(() => {
    if (document) dispatch(progressActions.hydrate(document));
  }, [document, documentResult.dataUpdatedAt]);

  const documentStatus = document?.status;
  useEffect(() => {
    if (documentStatus === "done" || documentStatus === "failed") {
      void queryClient.invalidateQueries({ queryKey: qk.materialsPrefix });
      void queryClient.invalidateQueries({ queryKey: qk.quota, exact: true });
      void queryClient.invalidateQueries({
        queryKey: qk.documentPlans,
        refetchType: "none",
      });
    }
  }, [documentStatus, queryClient]);

  const {
    status: sseStatus,
    failures,
    reconnect,
  } = useEventStream({
    url: apiOrigin
      ? `/api/v1/documents/${documentId}/events`
      : `/api/wizard-events?document=${encodeURIComponent(documentId)}`,
    enabled:
      document?.status === "generating" ||
      document?.status === "done" ||
      (document?.status === "failed" && !document.error_code),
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

      if (event === "error" || event === "document_done") {
        // Widget fallback and part failure share an event shape; only the document confirms the outcome.
        if (event === "error" && !part_id)
          dispatch(progressActions.fatalError(error_code ?? "unknown_error"));
        void queryClient.invalidateQueries({
          queryKey: DOCUMENT_QUERY_KEY(documentId),
          exact: true,
        });
      } else {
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
      }
      if (message)
        dispatch(progressActions.stageEvent(eventId, timestamp, message));
    },
  });
  return {
    state,
    sseStatus,
    connectionLost: failures >= 5,
    reconnect,
    documentQuery: documentResult,
  };
}
