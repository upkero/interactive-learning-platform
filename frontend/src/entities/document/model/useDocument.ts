"use client";

import { useQuery } from "@tanstack/react-query";
import { apiClient, unwrap, qk } from "@/shared/api";
import type { components } from "@/shared/api/schema";

export const DOCUMENT_QUERY_KEY = (documentId: string) =>
  qk.document(documentId);

export type DocumentOut = components["schemas"]["DocumentOut"];
export type PartSummaryOut = components["schemas"]["PartSummaryOut"];
export type PartOut = components["schemas"]["PartOut"];
export type TopicNodeOut = components["schemas"]["TopicNodeOut"];
export type TopicTreeOut = components["schemas"]["TopicTreeOut"];
export type GenerateRequest = components["schemas"]["GenerateRequest"];
export type GenerateResponse = components["schemas"]["GenerateResponse"];
export type PlanRequest = components["schemas"]["PlanRequest"];
export type PlanResponse = components["schemas"]["PlanResponse"];

export interface DocumentPart {
  id: string;
  index: number;
  title: string;
  status: PartSummaryOut["status"];
  content?: string;
  error_code?: string;
  key_terms?: { term: string; definition: string }[];
  widget_status?: "pending" | "ready" | "fallback";
  quiz_status?: "not_started" | "in_progress" | "completed";
  quiz_score?: { correct: number; total: number };
}

export function getFirstPublishedPart(parts: DocumentOut["parts"]) {
  return parts
    .filter((part) => part.status === "published")
    .sort((a, b) => a.index - b.index)
    .at(0);
}

export function documentQuery(documentId: string | null) {
  return {
    queryKey: qk.document(documentId),
    enabled: documentId !== null,
    queryFn: ({ signal }: { signal: AbortSignal }) =>
      unwrap(
        apiClient.GET("/api/v1/documents/{document_id}", {
          params: { path: { document_id: documentId ?? "" } },
          signal,
        })
      ),
  };
}

export function useDocument(
  documentId: string | null,
  options?: { refetchInterval?: number | false }
) {
  return useQuery({ ...documentQuery(documentId), ...options });
}

export function useDocumentTopics(documentId: string | null) {
  return useQuery({
    queryKey: qk.documentTopics(documentId),
    enabled: !!documentId,
    queryFn: async () => {
      if (!documentId) throw new Error("Document ID is required");
      const data = await unwrap(
        apiClient.GET("/api/v1/documents/{document_id}/topics", {
          params: { path: { document_id: documentId } },
        })
      );
      return data.topics;
    },
  });
}

export function useDocumentParts(documentId: string | null) {
  return useQuery({
    ...documentQuery(documentId),
    select: (document) => document.parts,
  });
}

export function usePart(partId: string | null) {
  return useQuery({
    queryKey: qk.part(partId),
    enabled: !!partId,
    queryFn: async () => {
      if (!partId) throw new Error("Part ID is required");
      return unwrap(
        apiClient.GET("/api/v1/parts/{part_id}", {
          params: { path: { part_id: partId } },
        })
      );
    },
  });
}
