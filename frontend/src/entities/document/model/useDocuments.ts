"use client";

import { useQuery } from "@tanstack/react-query";
import { apiClient, unwrap, qk } from "@/shared/api";
import type { components } from "@/shared/api/schema";

export const MATERIALS_QUERY_KEY = qk.materials;

export type MaterialOut = components["schemas"]["MaterialOut"];
export type MaterialStatus = MaterialOut["status"];

export function useMaterials(filter: "mine" | "shared" = "mine") {
  return useQuery({
    queryKey: qk.materials(filter),
    meta: { refreshOnMount: true },
    queryFn: async ({ signal }) => {
      return unwrap(
        apiClient.GET("/api/v1/me/materials", {
          params: { query: { filter } },
          signal,
        })
      );
    },
  });
}

export function getMaterialRoute(material: MaterialOut): string {
  const { document_id: id, status } = material;

  switch (status) {
    case "uploaded":
    case "parsing":
      return `/upload?document=${id}`;
    case "parsed":
    case "failed":
      return `/documents/${id}/topics`;
    case "generating":
      return `/documents/${id}/progress`;
    case "done":
      // List response doesn't include parts array, fall back to progress page
      return `/documents/${id}/progress`;
    default:
      return `/documents/${id}/progress`;
  }
}
