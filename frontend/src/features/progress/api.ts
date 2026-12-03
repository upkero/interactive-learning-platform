"use client";

import { useEffect, useReducer, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { useEventStream } from "@/shared/lib/sse/useEventStream";
import { useDocument, DOCUMENT_QUERY_KEY } from "@/entities/document";
import { qk } from "@/shared/api";
import {
  initializeProgressState,
  progressReducer,
  progressActions,
} from "./model";

const progressPayload = z.object({
  ts: z.string().optional(),
  message: z.string().optional(),
  part_id: z.string().optional(),
  stage: z.string().optional(),
  error_code: z.string().optional(),
});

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

  const { status: sseStatus, reconnect } = useEventStream({
    url: `/api/v1/documents/${documentId}/events`,
    enabled:
      document?.status === "generating" &&
      !state.hasRedirected &&
      !state.errorCode,
    maxReconnectAttempts: 5,
    onConnectionFailure: () => {
      dispatch(progressActions.reconnectAttempt());
    },
    onEvent: ({ id, event, data }) => {
      const payload = progressPayload.safeParse(data);
      if (!payload.success) return;

      const { ts, message, part_id, stage, error_code } = payload.data;
      const streamTime = ts ? Date.parse(ts) : NaN;
      const timestamp = Number.isFinite(streamTime) ? streamTime : Date.now();
      const eventId = id ?? `${event}:${String(timestamp)}`;

      if (
        event === "stage" ||
        event === "part_status" ||
        event === "part_ready"
      ) {
        if (event !== "stage") {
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
  useEffect(() => {
    if (sseStatus === "open") dispatch(progressActions.reconnectSuccess());
  }, [sseStatus]);

  return { state, sseStatus, reconnect, documentQuery };
}
