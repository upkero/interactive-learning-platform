/** Real React DevTools backend + store; no synthesized fiber/profile measurements. */
import * as backend from "react-devtools-inline/backend";
import {
  createBridge,
  createStore,
  initialize as initializeFrontend,
} from "react-devtools-inline/frontend";
const frame = document.createElement("iframe");
frame.title = "Maximum primitive scenario";
frame.style.cssText = "border:0;width:850px;height:1100px";
document.body.append(frame);
const target = frame.contentWindow!;
// React 19.2+ emits this native Performance Tracks interval after mutation and
// layout work. Profiler.actualDuration and DevTools commitData.duration measure
// render instead. Preserve the native call and capture its explicit endpoints.
// https://react.dev/reference/dev-tools/react-performance-tracks#scheduler
const commitMeasurements: {
  startTime: number;
  endTime: number;
  durationMs: number;
}[] = [];
const frameConsole = (target as Window & typeof globalThis).console;
const nativeTimestamp = frameConsole.timeStamp.bind(frameConsole) as (
  ...args: unknown[]
) => void;
frameConsole.timeStamp = (...args: unknown[]) => {
  const [name, startTime, endTime, , track] = args;
  if (
    name === "Commit" &&
    track === "Scheduler ⚛" &&
    typeof startTime === "number" &&
    typeof endTime === "number"
  ) {
    commitMeasurements.push({
      startTime,
      endTime,
      durationMs: endTime - startTime,
    });
  }
  nativeTimestamp(...args);
};
backend.initialize(target); // Must precede React DOM initialization in this realm.
type Message = { event: string; payload: unknown };
const frontendListeners = new Set<(message: Message) => void>();
const backendListeners = new Set<(message: Message) => void>();
const wall = (
  listeners: Set<(message: Message) => void>,
  destination: Set<(message: Message) => void>
) => ({
  listen(listener: (message: Message) => void) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  send(event: string, payload: unknown) {
    queueMicrotask(() =>
      destination.forEach((listener) => listener({ event, payload }))
    );
  },
});
const backendBridge = backend.createBridge(
  target,
  wall(backendListeners, frontendListeners)
);
const frontendBridge = createBridge(
  target,
  wall(frontendListeners, backendListeners)
);
const store = createStore(frontendBridge);
initializeFrontend(target, { bridge: frontendBridge, store });
backend.activate(target, { bridge: backendBridge });
Object.assign(window, {
  graspDevtools: {
    commits: () => commitMeasurements.slice(),
    resetCommits: () => {
      commitMeasurements.length = 0;
    },
    ready: () => store.roots.length > 0,
    start: () => store.profilerStore.startProfiling(),
    stop: () => store.profilerStore.stopProfiling(),
    complete: () =>
      store.profilerStore.didRecordCommits &&
      !store.profilerStore.isProcessingData,
    export: () => {
      const data = store.profilerStore.profilingData;
      if (!data) throw new Error("DevTools did not record a profile");
      // React DevTools export v5: maps are entry arrays; roots are a value array.
      return JSON.parse(
        JSON.stringify(
          { version: 5, dataForRoots: Array.from(data.dataForRoots.values()) },
          (_key, value) =>
            value instanceof Map ? Array.from(value.entries()) : value
        )
      );
    },
  },
});
target.document.open();
target.document.write(
  `<!doctype html><html><head><link rel="stylesheet" href="${new URL("style.css", location.href)}"></head><body style="margin:0"><div id="root"></div><script type="module" src="${new URL("app.js", location.href)}"></script></body></html>`
);
target.document.close();
