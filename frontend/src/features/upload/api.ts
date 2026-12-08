"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient, unwrap, ApiError } from "@/shared/api";
import type { components } from "@/shared/api/schema";
import {
  useEventStream,
  type SseEventMessage,
} from "@/shared/lib/sse/useEventStream";
import {
  MATERIALS_QUERY_KEY,
  parseSseEvent,
  useDocument,
  type SseEvent,
} from "@/entities/document";
import { apiOrigin } from "@/shared/config/env";
import { localeFromPath } from "@/shared/i18n/config";

export type UploadProgressCallback = (percent: number) => void;

interface UseUploadDocumentOptions {
  onProgress?: UploadProgressCallback;
}

interface UseUploadDocumentResult {
  mutate: (formData: FormData) => void;
  mutateAsync: (
    formData: FormData
  ) => Promise<components["schemas"]["DocumentCreatedOut"]>;
  isPending: boolean;
  isError: boolean;
  isSuccess: boolean;
  error: Error | null;
  data: components["schemas"]["DocumentCreatedOut"] | undefined;
  reset: () => void;
}

/**
 * Upload a document file using XMLHttpRequest to support progress tracking.
 * POST /api/v1/documents with FormData
 */
export function useUploadDocument(
  options: UseUploadDocumentOptions = {}
): UseUploadDocumentResult {
  const { onProgress } = options;
  const queryClient = useQueryClient();

  return useMutation({
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: MATERIALS_QUERY_KEY("mine"),
      });
    },
    mutationFn: async (
      formData: FormData
    ): Promise<components["schemas"]["DocumentCreatedOut"]> => {
      return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${apiOrigin}/api/v1/documents`);
        xhr.withCredentials = true;
        xhr.setRequestHeader(
          "Accept-Language",
          localeFromPath(window.location.pathname)
        );

        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable && event.total > 0 && onProgress) {
            const percent = Math.round((event.loaded / event.total) * 100);
            onProgress(percent);
          }
        };

        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300) {
            try {
              const data = JSON.parse(
                xhr.responseText
              ) as components["schemas"]["DocumentCreatedOut"];
              resolve(data);
            } catch {
              reject(
                new ApiError(
                  xhr.status,
                  "unknown_error",
                  "Invalid JSON response"
                )
              );
            }
          } else {
            let payload: unknown = null;
            try {
              payload = JSON.parse(xhr.responseText);
            } catch {
              // No body or invalid JSON
            }
            if (payload) {
              reject(ApiError.fromPayload(xhr.status, payload));
            } else if (xhr.status >= 500) {
              reject(
                new ApiError(
                  xhr.status,
                  "unknown_error",
                  `Server error: ${xhr.statusText}`
                )
              );
            } else {
              reject(
                new ApiError(
                  xhr.status,
                  "internal_server_error",
                  xhr.statusText
                )
              );
            }
          }
        };

        xhr.onerror = () => {
          reject(new ApiError(0, "network_error", "Network error"));
        };

        xhr.ontimeout = () => {
          reject(new ApiError(0, "network_error", "Request timeout"));
        };

        xhr.send(formData);
      });
    },
  });
}

/**
 * Import a Google Docs document.
 * POST /api/v1/documents/import with JSON { url }
 */
export function useImportGdocs() {
  const queryClient = useQueryClient();

  return useMutation({
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: MATERIALS_QUERY_KEY("mine"),
      });
    },
    mutationFn: async (
      url: string
    ): Promise<components["schemas"]["DocumentCreatedOut"]> => {
      return unwrap(
        apiClient.POST("/api/v1/documents/import", {
          body: { url },
        })
      );
    },
  });
}

export function useParsingProgress(
  documentId: string,
  active: boolean,
  onEvent: (event: SseEventMessage<SseEvent["data"]>) => void
) {
  const { status: sseStatus } = useEventStream({
    url: `/api/v1/documents/${documentId}/events`,
    enabled: active,
    parse: parseSseEvent,
    isFinal: ({ event }) => event === "error" || event === "document_done",
    onEvent,
  });

  // Ingest currently publishes stages and failures; completion is recorded on the document.
  const documentQuery = useDocument(documentId, {
    refetchInterval: active ? 2500 : false,
  });
  return { documentQuery, sseStatus };
}
