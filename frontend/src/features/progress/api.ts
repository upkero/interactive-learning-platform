"use client";

import { useEffect, useReducer } from "react";
import {
  type QueryClient,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useLocale } from "next-intl";
import { z } from "zod";
import { useEventStream } from "@/shared/lib/sse/useEventStream";
import {
  isFinalEvent,
  parseSseEvent,
  documentQuery,
  DOCUMENT_QUERY_KEY,
} from "@/entities/document";
import type { PartOut } from "@/entities/part";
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

function invalidateUnpublishedPart(queryClient: QueryClient, partId: string) {
  const queryKey = qk.part(partId);
  const cached = queryClient.getQueryState<PartOut>(queryKey);
  if (!cached || cached.data?.status === "published" || cached.isInvalidated)
    return;

  const filters = { queryKey, exact: true };
  if (cached.data) {
    void queryClient.invalidateQueries(filters);
  } else if (cached.fetchStatus !== "idle") {
    // Invalidation alone would reuse an initial request started before publication.
    void queryClient
      .cancelQueries(filters)
      .then(() => queryClient.invalidateQueries(filters));
  }
}

export function useProgressState(documentId: string) {
  const locale = useLocale();
  const queryClient = useQueryClient();
  const documentResult = useQuery({
    ...documentQuery(documentId),
    refetchOnMount: "always",
    refetchInterval: (query) =>
      query.state.data?.status === "generating" ||
      query.state.data?.latest_generation?.outcome === "generating"
        ? 5_000
        : false,
  });
  const document = documentResult.data;
  const [state, dispatch] = useReducer(
    progressReducer,
    document ?? { parts: [], status: "generating" },
    initializeProgressState
  );
  useEffect(() => {
    if (!document) return;
    for (const part of document.parts) {
      if (part.status === "published") {
        invalidateUnpublishedPart(queryClient, part.id);
      }
    }
    dispatch(progressActions.hydrate(document));
  }, [document, documentResult.dataUpdatedAt, queryClient]);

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
    url: `/api/v1/documents/${documentId}/events?${new URLSearchParams({ locale })}`,
    parse: parseSseEvent,
    enabled:
      document?.status === "generating" ||
      document?.status === "done" ||
      (document?.status === "failed" && !document.error_code),
    maxReconnectAttempts: 5,
    isFinal: isFinalEvent,
    onEvent: ({ id, event, data }) => {
      const { ts, message, part_id, stage, error_code, key_terms } = data;
      const timestamp = Date.parse(ts);
      const eventId = id ?? `${event}:${String(timestamp)}`;

      for (const term of key_terms ?? []) {
        dispatch(progressActions.keyTerm(eventId, timestamp, term, ""));
      }

      if (
        part_id &&
        (event === "part_ready" ||
          (event === "part_status" && stage === "published"))
      ) {
        invalidateUnpublishedPart(queryClient, part_id);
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
        dispatch(
          progressActions.stageEvent(
            eventId,
            timestamp,
            message,
            event === "stage" && !part_id
          )
        );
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
