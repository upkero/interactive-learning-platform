"use client";

import { useMutation } from "@tanstack/react-query";
import { apiClient, isApiError, unwrap, qk } from "@/shared/api";
import type { components } from "@/shared/api/schema";
import { useQueryClient } from "@tanstack/react-query";

export type GenerateRequest = components["schemas"]["GenerateRequest"];
export type GenerateResponse = components["schemas"]["GenerateResponse"];
export type PlanResponse = components["schemas"]["PlanResponse"];
export type PlannedPartOut = components["schemas"]["PlannedPartOut"];

export { useDocumentPlan as usePlan } from "@/entities/document";

/**
 * Start document generation with the selected topics and parameters.
 * POST /api/v1/documents/{document_id}/generate
 * Body: { topic_ids: string[], answers: GenerateRequest }
 */
export function useStartGeneration() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      documentId,
      topicIds,
      answers,
    }: {
      documentId: string;
      topicIds: string[];
      answers: GenerateRequest["answers"];
    }) => {
      return unwrap(
        apiClient.POST("/api/v1/documents/{document_id}/generate", {
          params: { path: { document_id: documentId } },
          body: { topic_ids: topicIds, answers },
        })
      );
    },
    onError: (error, { documentId }) => {
      if (isApiError(error) && error.code === "quota_exceeded") {
        void queryClient.invalidateQueries({
          queryKey: qk.documentPlans(documentId),
          refetchType: "none",
        });
        void queryClient.invalidateQueries({ queryKey: qk.quota });
      }
    },
    onSuccess: async (_data, variables) => {
      // Invalidate related queries
      void queryClient.invalidateQueries({ queryKey: qk.quota });
      void queryClient.invalidateQueries({ queryKey: qk.materialsPrefix });
      await queryClient.invalidateQueries({
        queryKey: qk.document(variables.documentId),
        exact: true,
      });
    },
  });
}
