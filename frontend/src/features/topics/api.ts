"use client";

import { useQuery } from "@tanstack/react-query";
import { apiClient, unwrap, qk } from "@/shared/api";
import type { components } from "@/shared/api/schema";

export type TopicNodeOut = components["schemas"]["TopicNodeOut"];
export type PlanResponse = components["schemas"]["PlanResponse"];
export type PlannedPartOut = components["schemas"]["PlannedPartOut"];

/**
 * Fetch topics for a document.
 * GET /api/v1/documents/{document_id}/topics
 */
export function useTopics(documentId: string | null) {
  return useQuery({
    queryKey: documentId
      ? qk.documentTopics(documentId)
      : ["document", "null", "topics"],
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

export { useDocumentPlan as usePlan } from "@/entities/document";
