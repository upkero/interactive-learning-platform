// Base query keys
const documentPlans = (documentId: string | null) =>
  ["document", documentId, "plan"] as const;

export const qk = {
  me: ["me"] as const,
  quota: ["me", "quota"] as const,
  materialsPrefix: ["materials"] as const,
  materials: (filter: "mine" | "shared" = "mine") =>
    ["materials", filter] as const,
  document: (documentId: string | null) => ["document", documentId] as const,
  documentTopics: (documentId: string | null) =>
    ["document", documentId, "topics"] as const,
  documentPlans,
  documentPlan: (documentId: string | null, sortedTopicIds: string[]) =>
    [...documentPlans(documentId), sortedTopicIds] as const,
  part: (partId: string | null) => ["part", partId] as const,
} as const;

// Type helpers for query key inference
export type MeQueryKey = typeof qk.me;
export type QuotaQueryKey = typeof qk.quota;
export type MaterialsQueryKey = ReturnType<typeof qk.materials>;
export type DocumentQueryKey = ReturnType<typeof qk.document>;
export type DocumentTopicsQueryKey = ReturnType<typeof qk.documentTopics>;
export type PartQueryKey = ReturnType<typeof qk.part>;
