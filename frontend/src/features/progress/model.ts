"use client";

import type { components } from "@/shared/api/schema";

/**
 * Part status from the API (PartSummaryOut.status)
 * These are the exact values from the backend - do not add "ready"
 */
export type PartStatus = components["schemas"]["PartSummaryOut"]["status"];

/**
 * PartSummaryOut type from the API schema
 */
export type PartSummaryOut = components["schemas"]["PartSummaryOut"];

/**
 * PartStatusEventData - the payload for part_status SSE event
 * which may include error_code for failed parts
 */
export interface PartStatusEventData extends PartSummaryOut {
  error_code?: string;
}

/**
 * Document status from the API (DocumentOut.status)
 */
export type DocumentStatus = components["schemas"]["DocumentOut"]["status"];

/**
 * A single stage log entry
 */
export interface StageLogEntry {
  eventId: string;
  timestamp: number;
  text: string;
  isDocumentStage?: boolean;
}

/**
 * A part in the progress view
 */
export interface PartInfo {
  id: string;
  index: number;
  title: string;
  status: PartStatus;
  errorCode?: string;
  startedAt?: number;
  publishedAt?: number;
  statusChangedAt?: number;
  lastEventAt?: number;
  lastEventStatus?: PartStatus;
}

/**
 * Key term extracted during generation
 */
export interface KeyTerm {
  term: string;
  definition: string;
}

/**
 * Progress state managed by the reducer
 */
export interface ProgressState {
  /** Hydrated parts from GET /documents/{id} */
  parts: PartInfo[];
  /** Stage log entries (max 200, deduplicated by eventId) */
  stageLog: StageLogEntry[];
  /** Key terms collected from SSE events */
  keyTerms: KeyTerm[];
  /** Current document status */
  documentStatus: DocumentStatus;
  /** ETA in seconds, null if no published parts yet */
  eta: number | null;
  errorCode: string | null;
}

/**
 * Progress action types
 */
type ProgressAction =
  | {
      type: "HYDRATE";
      payload: {
        document: { parts: PartSummaryOut[]; status: DocumentStatus };
      };
    }
  | {
      type: "STAGE_EVENT";
      payload: {
        eventId: string;
        timestamp: number;
        stage: string;
        isDocumentStage?: boolean;
      };
    }
  | {
      type: "PART_STATUS";
      payload: {
        eventId: string;
        timestamp: number;
        part: PartStatusEventData;
      };
    }
  | {
      type: "KEY_TERM";
      payload: {
        eventId: string;
        timestamp: number;
        term: string;
        definition: string;
      };
    }
  | { type: "FATAL_ERROR"; payload: { errorCode: string } };

/**
 * Maximum number of stage log entries to keep
 */
const MAX_STAGE_LOG_ENTRIES = 200;

/**
 * Initialize state from document data (hydration from GET /documents/{id})
 */
export function initializeProgressState(document: {
  parts: PartSummaryOut[];
  status: DocumentStatus;
}): ProgressState {
  const parts: PartInfo[] = document.parts.map((p) => ({
    id: p.id,
    index: p.index,
    title: p.title,
    status: p.status,
    statusChangedAt: snapshotTime(p),
  }));

  return {
    parts,
    stageLog: [],
    keyTerms: [],
    documentStatus: document.status,
    eta: null,
    errorCode: null,
  };
}

/**
 * Calculate ETA from part durations
 */
export function calculateEtaFromDurations(
  completedDurations: number[],
  remainingCount: number
): number | null {
  if (completedDurations.length === 0 || remainingCount === 0) {
    return null;
  }

  const avgDuration =
    completedDurations.reduce((a, b) => a + b, 0) / completedDurations.length;
  return Math.ceil(avgDuration * remainingCount);
}

const partStatusOrder: Record<PartStatus, number> = {
  queued: 0,
  main_pass: 1,
  resolving: 2,
  assembling: 3,
  published: 4,
  failed: 4,
};

function snapshotTime(part: PartSummaryOut): number | undefined {
  const timestamp = Date.parse(part.stage_changed_at ?? "");
  return Number.isFinite(timestamp) ? timestamp : undefined;
}

function calculateEta(parts: PartInfo[], status: DocumentStatus) {
  if (status !== "generating") return null;
  const durations = parts.flatMap(({ status, startedAt, publishedAt }) =>
    status === "published" &&
    startedAt !== undefined &&
    publishedAt !== undefined &&
    publishedAt >= startedAt
      ? [(publishedAt - startedAt) / 1000]
      : []
  );
  return calculateEtaFromDurations(
    durations,
    parts.filter((part) => partStatusOrder[part.status] < 4).length
  );
}

/**
 * Progress reducer - pure function with no side effects
 */
export function progressReducer(
  state: ProgressState,
  action: ProgressAction
): ProgressState {
  switch (action.type) {
    case "HYDRATE": {
      const { document } = action.payload;
      const previousParts = new Map(state.parts.map((part) => [part.id, part]));
      const parts = document.parts.map((part) => {
        const previous = previousParts.get(part.id);
        const statusChangedAt = snapshotTime(part);
        const previousTime = previous?.statusChangedAt;
        if (
          previous &&
          ((previousTime !== undefined &&
            statusChangedAt !== undefined &&
            previousTime > statusChangedAt) ||
            (partStatusOrder[previous.status] === 4 &&
              partStatusOrder[part.status] < 4))
        ) {
          return previous;
        }
        const requeued =
          part.status === "queued" && previous?.status !== "queued";
        return {
          ...previous,
          id: part.id,
          index: part.index,
          title: part.title,
          status: part.status,
          statusChangedAt: statusChangedAt ?? previousTime,
          ...(requeued && {
            startedAt: undefined,
            publishedAt: undefined,
            errorCode: undefined,
          }),
        };
      });
      return {
        ...state,
        parts,
        documentStatus: document.status,
        eta: calculateEta(parts, document.status),
      };
    }

    case "STAGE_EVENT": {
      // Deduplicate by eventId
      const exists = state.stageLog.some(
        (entry) => entry.eventId === action.payload.eventId
      );
      if (exists) {
        return state;
      }

      const newEntry: StageLogEntry = {
        eventId: action.payload.eventId,
        timestamp: action.payload.timestamp,
        text: action.payload.stage,
        isDocumentStage: action.payload.isDocumentStage,
      };

      // Add new entry at the end (newest last), trim to MAX_STAGE_LOG_ENTRIES
      const newStageLog = [...state.stageLog, newEntry].slice(
        -MAX_STAGE_LOG_ENTRIES
      );

      return {
        ...state,
        stageLog: newStageLog,
      };
    }

    case "PART_STATUS": {
      // Deduplicate by eventId - check if we already processed this event
      const eventId = action.payload.eventId;
      const eventExists = state.stageLog.some(
        (entry) => entry.eventId === eventId
      );
      if (eventExists) {
        return state;
      }

      const part = action.payload.part;
      const existing = state.parts.find((entry) => entry.id === part.id);
      const { timestamp } = action.payload;
      if (
        existing?.lastEventAt !== undefined &&
        timestamp < existing.lastEventAt
      )
        return state;

      const requeued = part.status === "queued";
      const streamCaughtUp =
        existing?.lastEventStatus !== undefined &&
        partStatusOrder[existing.lastEventStatus] >=
          partStatusOrder[existing.status];
      const previousTime = existing?.statusChangedAt;
      const olderThanSnapshot =
        previousTime !== undefined && timestamp < previousTime;
      // Preserve the visible snapshot during replay, while accepting a fresh retry
      // even when the stream has not yet sent the stage shown in the snapshot.
      const applyRequeue =
        requeued &&
        existing &&
        partStatusOrder[existing.status] < 4 &&
        (streamCaughtUp ||
          (previousTime !== undefined && timestamp > previousTime));
      const status =
        existing &&
        (olderThanSnapshot ||
          (partStatusOrder[existing.status] >= partStatusOrder[part.status] &&
            !applyRequeue))
          ? existing.status
          : part.status;
      const statusChangedAt =
        !olderThanSnapshot && status === part.status
          ? timestamp
          : existing?.statusChangedAt;
      const startedAt = requeued
        ? undefined
        : part.status === "main_pass" &&
            !(olderThanSnapshot && existing?.status === "queued")
          ? (existing?.startedAt ?? timestamp)
          : existing?.startedAt;
      const publishedAt = requeued
        ? undefined
        : part.status === "published"
          ? (existing?.publishedAt ?? timestamp)
          : existing?.publishedAt;
      const errorCode = requeued
        ? undefined
        : (part.error_code ?? existing?.errorCode);
      if (
        existing &&
        status === existing.status &&
        startedAt === existing.startedAt &&
        publishedAt === existing.publishedAt &&
        errorCode === existing.errorCode &&
        existing.statusChangedAt === statusChangedAt &&
        existing.lastEventAt === timestamp &&
        existing.lastEventStatus === part.status
      ) {
        return state;
      }

      const updatedPart = {
        id: part.id,
        index: part.index,
        title: part.title,
        status,
        startedAt,
        publishedAt,
        errorCode,
        statusChangedAt,
        lastEventAt: timestamp,
        lastEventStatus: part.status,
      };
      const parts = existing
        ? state.parts.map((entry) =>
            entry.id === part.id ? updatedPart : entry
          )
        : [...state.parts, updatedPart].sort((a, b) => a.index - b.index);
      return {
        ...state,
        parts,
        eta: calculateEta(parts, state.documentStatus),
      };
    }

    case "KEY_TERM": {
      // Deduplicate by eventId (though key_term events may not have unique IDs)
      const newTerm: KeyTerm = {
        term: action.payload.term,
        definition: action.payload.definition,
      };

      // Avoid duplicates by term
      const termExists = state.keyTerms.some((kt) => kt.term === newTerm.term);
      if (termExists) {
        return state;
      }

      return {
        ...state,
        keyTerms: [...state.keyTerms, newTerm],
      };
    }

    case "FATAL_ERROR":
      return { ...state, errorCode: action.payload.errorCode };

    default:
      return state;
  }
}

/**
 * Create action creators for use with dispatch
 */
export const progressActions = {
  hydrate: (document: { parts: PartSummaryOut[]; status: DocumentStatus }) => ({
    type: "HYDRATE" as const,
    payload: { document },
  }),
  stageEvent: (
    eventId: string,
    timestamp: number,
    stage: string,
    isDocumentStage?: boolean
  ) => ({
    type: "STAGE_EVENT" as const,
    payload: { eventId, timestamp, stage, isDocumentStage },
  }),
  partStatus: (
    eventId: string,
    timestamp: number,
    part: PartStatusEventData
  ) => ({
    type: "PART_STATUS" as const,
    payload: { eventId, timestamp, part },
  }),
  keyTerm: (
    eventId: string,
    timestamp: number,
    term: string,
    definition: string
  ) => ({
    type: "KEY_TERM" as const,
    payload: { eventId, timestamp, term, definition },
  }),
  fatalError: (errorCode: string) => ({
    type: "FATAL_ERROR" as const,
    payload: { errorCode },
  }),
};
