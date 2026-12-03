import { describe, it, expect } from "vitest";
import {
  progressReducer,
  progressActions,
  initializeProgressState,
  calculateEtaFromDurations,
  type ProgressState,
  type PartStatus,
  type PartSummaryOut,
  type PartStatusEventData,
  type DocumentStatus,
} from "./model";

describe("progressReducer", () => {
  const createMockPart = (
    overrides: Partial<PartSummaryOut> = {}
  ): PartSummaryOut => ({
    id: "part-1",
    index: 1,
    title: "Test Part",
    status: "queued",
    ...overrides,
  });

  const createMockDocument = (
    parts: PartSummaryOut[] = [],
    status: DocumentStatus = "generating"
  ) => ({
    parts,
    status,
  });

  describe("initializeProgressState", () => {
    it("should create initial state from document with parts", () => {
      const parts = [
        createMockPart({ id: "part-1", status: "queued" }),
        createMockPart({ id: "part-2", status: "main_pass" }),
      ];
      const document = createMockDocument(parts);

      const state = initializeProgressState(document);

      expect(state.parts).toHaveLength(2);
      expect(state.parts[0].id).toBe("part-1");
      expect(state.parts[0].status).toBe("queued");
      expect(state.parts[1].status).toBe("main_pass");
      expect(state.stageLog).toHaveLength(0);
      expect(state.keyTerms).toHaveLength(0);
      expect(state.documentStatus).toBe("generating");
      expect(state.eta).toBeNull(); // No published parts yet
      expect(state.errorCode).toBeNull();
    });

    it("should handle empty parts array", () => {
      const document = createMockDocument([]);

      const state = initializeProgressState(document);

      expect(state.parts).toHaveLength(0);
      expect(state.eta).toBeNull();
    });
  });

  describe("HYDRATE action", () => {
    it("should replace state with hydrated data", () => {
      const initialState: ProgressState = {
        parts: [],
        stageLog: [{ eventId: "old", timestamp: 1000, text: "old" }],
        keyTerms: [{ term: "old", definition: "old" }],
        documentStatus: "uploaded",
        eta: 100,
        errorCode: "some_error",
      };

      const parts = [createMockPart({ id: "part-1", status: "published" })];
      const action = progressActions.hydrate(
        createMockDocument(parts, "generating")
      );
      const newState = progressReducer(initialState, action);

      expect(newState.parts).toHaveLength(1);
      expect(newState.parts[0].status).toBe("published");
      expect(newState.documentStatus).toBe("generating");
      expect(newState.stageLog).toHaveLength(1);
      expect(newState.keyTerms).toHaveLength(1); // Reset
      expect(newState.eta).toBeNull(); // No published parts in new data
      expect(newState.errorCode).toBe("some_error");
    });
  });

  describe("STAGE_EVENT action", () => {
    it("should add stage event to log", () => {
      const initialState = initializeProgressState(createMockDocument());
      const action = progressActions.stageEvent(
        "evt-1",
        1000,
        "stage: parsing"
      );
      const newState = progressReducer(initialState, action);

      expect(newState.stageLog).toHaveLength(1);
      expect(newState.stageLog[0].eventId).toBe("evt-1");
      expect(newState.stageLog[0].text).toBe("stage: parsing");
      expect(newState.stageLog[0].timestamp).toBe(1000);
    });

    it("should deduplicate by eventId", () => {
      let state = initializeProgressState(createMockDocument());
      state = progressReducer(
        state,
        progressActions.stageEvent("evt-1", 1000, "stage 1")
      );
      state = progressReducer(
        state,
        progressActions.stageEvent("evt-1", 2000, "stage 2")
      );

      expect(state.stageLog).toHaveLength(1);
      expect(state.stageLog[0].text).toBe("stage 1"); // First one kept
    });

    it("should limit log to 200 entries", () => {
      let state = initializeProgressState(createMockDocument());

      for (let i = 0; i < 250; i++) {
        const eventId = `evt-${String(i)}`;
        const stageText = `stage ${String(i)}`;
        state = progressReducer(
          state,
          progressActions.stageEvent(eventId, i, stageText)
        );
      }

      expect(state.stageLog).toHaveLength(200);
      expect(state.stageLog[0].eventId).toBe("evt-50"); // First 50 trimmed
      expect(state.stageLog[199].eventId).toBe("evt-249");
    });
  });

  describe("PART_STATUS action", () => {
    it("uses elapsed server event time for ETA once a part is published", () => {
      const first = {
        id: "part-1",
        title: "First",
        index: 0,
        status: "queued" as const,
      };
      const second = {
        id: "part-2",
        title: "Second",
        index: 1,
        status: "queued" as const,
      };
      let state = initializeProgressState({
        parts: [first, second],
        status: "generating",
      });

      state = progressReducer(
        state,
        progressActions.partStatus("start", 1_000, {
          ...first,
          status: "main_pass",
        })
      );
      expect(state.eta).toBeNull();

      const publish = progressActions.partStatus("finish", 13_000, {
        ...first,
        status: "published",
      });
      state = progressReducer(state, publish);
      expect(state.eta).toBe(12);
      expect(progressReducer(state, publish)).toBe(state);
    });

    it("should add new part", () => {
      const initialState = initializeProgressState(createMockDocument());
      const part = createMockPart({
        id: "part-new",
        index: 5,
        status: "main_pass",
      });
      const action = progressActions.partStatus("evt-1", 1000, part);
      const newState = progressReducer(initialState, action);

      expect(newState.parts).toHaveLength(1);
      expect(newState.parts[0].id).toBe("part-new");
      expect(newState.parts[0].status).toBe("main_pass");
    });

    it("should update existing part status", () => {
      const parts = [createMockPart({ id: "part-1", status: "queued" })];
      const initialState = initializeProgressState(createMockDocument(parts));

      const updatedPart = createMockPart({ id: "part-1", status: "published" });
      const action = progressActions.partStatus("evt-1", 1000, updatedPart);
      const newState = progressReducer(initialState, action);

      expect(newState.parts).toHaveLength(1);
      expect(newState.parts[0].status).toBe("published");
    });

    it("should sort parts by index", () => {
      const initialState = initializeProgressState(createMockDocument());
      const part2 = createMockPart({
        id: "part-2",
        index: 2,
        status: "queued",
      });
      const part1 = createMockPart({
        id: "part-1",
        index: 1,
        status: "queued",
      });

      let state = progressReducer(
        initialState,
        progressActions.partStatus("evt-2", 1000, part2)
      );
      state = progressReducer(
        state,
        progressActions.partStatus("evt-1", 1000, part1)
      );

      expect(state.parts[0].index).toBe(1);
      expect(state.parts[1].index).toBe(2);
    });

    it("should handle all valid part statuses", () => {
      const statuses: PartStatus[] = [
        "queued",
        "main_pass",
        "resolving",
        "assembling",
        "published",
        "failed",
      ];

      for (const status of statuses) {
        const initialState = initializeProgressState(createMockDocument());
        const part = createMockPart({ id: `part-${status}`, status });
        const action = progressActions.partStatus("evt-1", 1000, part);
        const newState = progressReducer(initialState, action);

        expect(newState.parts[0].status).toBe(status);
      }
    });

    it("should include errorCode for failed parts", () => {
      const initialState = initializeProgressState(createMockDocument());
      const part: PartStatusEventData = {
        id: "part-1",
        index: 1,
        title: "Test Part",
        status: "failed",
        error_code: "generation_failed",
      };
      const action = progressActions.partStatus("evt-1", 1000, part);
      const newState = progressReducer(initialState, action);

      expect(newState.parts[0].status).toBe("failed");
      expect(newState.parts[0].errorCode).toBe("generation_failed");
    });
  });

  describe("KEY_TERM action", () => {
    it("should add key term", () => {
      const initialState = initializeProgressState(createMockDocument());
      const action = progressActions.keyTerm(
        "evt-1",
        1000,
        "term1",
        "definition1"
      );
      const newState = progressReducer(initialState, action);

      expect(newState.keyTerms).toHaveLength(1);
      expect(newState.keyTerms[0].term).toBe("term1");
      expect(newState.keyTerms[0].definition).toBe("definition1");
    });

    it("should deduplicate by term", () => {
      let state = initializeProgressState(createMockDocument());
      state = progressReducer(
        state,
        progressActions.keyTerm("evt-1", 1000, "term1", "definition1")
      );
      state = progressReducer(
        state,
        progressActions.keyTerm("evt-2", 2000, "term1", "definition2")
      );

      expect(state.keyTerms).toHaveLength(1);
      expect(state.keyTerms[0].definition).toBe("definition1"); // First one kept
    });
  });

  it.each(["done", "failed"] as const)(
    "reconciles the final %s snapshot without losing the log",
    (outcome) => {
      const parts = [
        createMockPart({ id: "first" }),
        createMockPart({ id: "second" }),
      ];
      let state = initializeProgressState(createMockDocument(parts));
      state = progressReducer(
        state,
        progressActions.stageEvent("event", 1000, "Generating")
      );
      state = progressReducer(
        state,
        progressActions.hydrate(
          createMockDocument(
            [
              {
                ...parts[0],
                status: outcome === "done" ? "published" : "failed",
              },
              { ...parts[1], status: "failed" },
            ],
            outcome
          )
        )
      );
      expect(state.documentStatus).toBe(outcome);
      expect(state.parts.map(({ status }) => status)).toEqual([
        outcome === "done" ? "published" : "failed",
        "failed",
      ]);
      expect(state.stageLog.map(({ text }) => text)).toEqual(["Generating"]);
    }
  );

  it("returns an active part to the queue and estimates from the new attempt", () => {
    const part = createMockPart();
    const waiting = createMockPart({ id: "waiting" });
    let state = initializeProgressState(createMockDocument([part, waiting]));
    const replay = (status: PartStatus, timestamp: number) => {
      state = progressReducer(
        state,
        progressActions.partStatus(String(timestamp), timestamp, {
          ...part,
          status,
        })
      );
    };
    replay("main_pass", 1000);
    replay("assembling", 2000);
    replay("queued", 4000);
    expect(state.parts[0].status).toBe("queued");
    expect(state.parts[0].startedAt).toBeUndefined();
    replay("assembling", 2000);
    expect(state.parts[0].status).toBe("queued");
    replay("main_pass", 8000);
    replay("published", 11000);
    expect(state.eta).toBe(3);
  });

  it("ignores a delayed snapshot but applies a newer requeue", () => {
    const part = createMockPart({
      status: "main_pass",
      stage_changed_at: new Date(1000).toISOString(),
    });
    let state = initializeProgressState(createMockDocument([part]));
    const resolving = progressActions.partStatus("resolving", 2000, {
      ...part,
      status: "resolving",
    });
    state = progressReducer(state, resolving);
    state = progressReducer(state, progressActions.hydrate(createMockDocument([part])));
    expect(state.parts[0].status).toBe("resolving");

    const queued = { ...part, status: "queued" as const, stage_changed_at: new Date(3000).toISOString() };
    state = progressReducer(state, progressActions.hydrate(createMockDocument([queued])));
    expect(state.parts[0].status).toBe("queued");
    state = progressReducer(state, resolving);
    expect(state.parts[0].status).toBe("queued");
  });

  it("accepts a fresh requeue SSE as the first event after hydration", () => {
    const part = createMockPart({
      status: "resolving",
      stage_changed_at: new Date(2000).toISOString(),
    });
    let state = initializeProgressState(createMockDocument([part]));
    state = progressReducer(
      state,
      progressActions.partStatus("retry", 3000, { ...part, status: "queued" })
    );
    expect(state.parts[0].status).toBe("queued");
    expect(state.parts[0].startedAt).toBeUndefined();
  });

  it("keeps a published card after an older active snapshot arrives", () => {
    const part = createMockPart({ status: "assembling" });
    let state = initializeProgressState(createMockDocument([part]));
    state = progressReducer(
      state,
      progressActions.partStatus("ready", 2000, {
        ...part,
        status: "published",
      })
    );
    state = progressReducer(
      state,
      progressActions.hydrate(createMockDocument([part]))
    );
    expect(state.parts[0].status).toBe("published");
  });

  it("rebuilds timing from historical SSE without rolling back published cards", () => {
    const part = createMockPart({ status: "published" });
    const waiting = createMockPart({ id: "waiting", status: "queued" });
    let state = initializeProgressState(createMockDocument([part, waiting]));
    state = progressReducer(
      state,
      progressActions.partStatus("start", 1000, {
        ...part,
        status: "main_pass",
      })
    );
    expect(state.parts[0].status).toBe("published");
    state = progressReducer(
      state,
      progressActions.partStatus("done", 7000, part)
    );
    expect(state.eta).toBe(6);
    state = progressReducer(
      state,
      progressActions.hydrate(createMockDocument([part, waiting]))
    );
    expect(state.eta).toBe(6);
  });
});

describe("calculateEtaFromDurations", () => {
  it("should return null when no completed durations", () => {
    expect(calculateEtaFromDurations([], 5)).toBeNull();
  });

  it("should return null when no remaining parts", () => {
    expect(calculateEtaFromDurations([10, 20, 30], 0)).toBeNull();
  });

  it("should calculate ETA as average * remaining", () => {
    // Average of [10, 20, 30] = 20, remaining = 2, ETA = 40
    expect(calculateEtaFromDurations([10, 20, 30], 2)).toBe(40);
  });

  it("should ceil the result", () => {
    // Average of [10, 10] = 10, remaining = 3, ETA = 30
    expect(calculateEtaFromDurations([10, 10], 3)).toBe(30);
  });
});
