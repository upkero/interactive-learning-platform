declare module "react-devtools-inline/backend" {
  export function initialize(target: Window): void;
  export function activate(target: Window, options?: { bridge: unknown }): void;
  export function createBridge(target: Window, wall: unknown): unknown;
}
declare module "react-devtools-inline/frontend" {
  export function initialize(
    target: Window,
    options: { bridge: unknown; store: ReturnType<typeof createStore> }
  ): unknown;
  export function createBridge(target: Window, wall: unknown): unknown;
  export function createStore(bridge: unknown): {
    roots: number[];
    profilerStore: {
      startProfiling(): void;
      stopProfiling(): void;
      isProcessingData: boolean;
      didRecordCommits: boolean;
      profilingData: { dataForRoots: Map<number, unknown> } | null;
    };
  };
}
