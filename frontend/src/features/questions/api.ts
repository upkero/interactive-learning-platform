"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiClient, unwrap, qk } from "@/shared/api";
import type { components } from "@/shared/api/schema";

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
    onError: async (error) => {
      if (!(error instanceof ApiError) || error.code !== "quota_exceeded")
        return;
      const queryKey = qk.documentPlans;
      await queryClient.cancelQueries({ queryKey });
      await queryClient.invalidateQueries({ queryKey, refetchType: "none" });
      void queryClient.invalidateQueries({ queryKey: qk.quota, exact: true });
    },
    onSuccess: async (_data, variables) => {
      const meKey = { queryKey: qk.me, exact: true };
      await queryClient.cancelQueries(meKey);
      queryClient.setQueryData<components["schemas"]["AuthUserOut"]>(
        qk.me,
        (profile) => profile && { ...profile, last_answers: variables.answers }
      );
      void queryClient.invalidateQueries(meKey);
      void queryClient.invalidateQueries({
        queryKey: qk.documentPlans,
        refetchType: "none",
      });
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
