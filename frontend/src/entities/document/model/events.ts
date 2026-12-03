import { z } from "zod";

export const SseEventType = z.enum([
  "stage",
  "part_status",
  "part_ready",
  "document_done",
  "error",
]);

const progressPayload = z.object({
  type: SseEventType,
  message: z.string(),
  ts: z.string().datetime({ offset: true }),
  part_id: z.string().uuid().optional(),
  stage: z.string().optional(),
  error_code: z.string().optional(),
  key_terms: z.array(z.string()).optional(),
});

const sseEvent = z
  .object({
    id: z.string().optional(),
    event: SseEventType,
    data: progressPayload,
  })
  .refine((message) => message.event === message.data.type);

export type SseEventType = z.infer<typeof SseEventType>;
export type SseEvent = z.infer<typeof sseEvent>;

export function isFinalEvent(message: { event: string }): boolean {
  return message.event === "document_done";
}

export function parseSseEvent(raw: {
  event: string;
  data: unknown;
  id?: string;
}): SseEvent | null {
  const result = sseEvent.safeParse(raw);
  return result.success ? result.data : null;
}
