"use client";

import { useQuery } from "@tanstack/react-query";
import { apiClient, unwrap, qk } from "@/shared/api";

/**
 * Generate a plan for the selected topics.
 * POST /api/v1/documents/{document_id}/plan
 * Body: { topic_ids: string[] }
 */
export function useDocumentPlan(
  documentId: string | null,
  topicIds: string[] | null
) {
  const sortedTopicIds = topicIds ? [...topicIds].sort() : [];

  return useQuery({
    queryKey: qk.documentPlan(documentId, sortedTopicIds),
    enabled: !!documentId && sortedTopicIds.length > 0,
    queryFn: async ({ signal }) => {
      if (!documentId) throw new Error("Document ID is required");
      if (sortedTopicIds.length === 0) throw new Error("No topic IDs provided");
      return unwrap(
        apiClient.POST("/api/v1/documents/{document_id}/plan", {
          params: { path: { document_id: documentId } },
          body: { topic_ids: sortedTopicIds },
          signal,
        })
      );
    },
  });
}
