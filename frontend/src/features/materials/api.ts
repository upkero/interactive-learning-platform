import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient, qk, unwrap } from "@/shared/api";

export function useShareMaterial(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (email: string) =>
      unwrap(
        apiClient.POST("/api/v1/materials/share", {
          body: { document_id: documentId, email },
        })
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: qk.document(documentId) }),
  });
}
