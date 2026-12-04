import type { WidgetScreen, WidgetScreenRequest } from "./widget-program";

const MAX_ACTIVE_WORKERS = 2;
const DEADLINE_MS = 4_500;
const queue: (() => void)[] = [];
let active = 0;

function startQueuedJobs(): void {
  while (active < MAX_ACTIVE_WORKERS && queue.length > 0) {
    queue.shift()?.();
  }
}

export function requestWidgetScreen(
  request: WidgetScreenRequest,
  receive: (result: WidgetScreen | null) => void
): () => void {
  let worker: Worker | undefined;
  let started = false;
  let closed = false;
  const expiresAt = performance.now() + DEADLINE_MS;

  function finish(result: WidgetScreen | null, notify = true): void {
    if (closed) return;
    closed = true;
    clearTimeout(deadline);
    worker?.terminate();
    if (started) {
      active--;
    } else {
      const index = queue.indexOf(start);
      if (index >= 0) queue.splice(index, 1);
    }
    queueMicrotask(startQueuedJobs);
    if (notify) receive(result);
  }

  function start(): void {
    if (performance.now() >= expiresAt) {
      finish(null);
      return;
    }
    started = true;
    active++;
    try {
      worker = new Worker(
        new URL("./widget-program.worker.ts", import.meta.url),
        {
          type: "module",
        }
      );
      worker.onmessage = (event: MessageEvent<WidgetScreen | null>) => {
        finish(performance.now() < expiresAt ? event.data : null);
      };
      worker.onerror = worker.onmessageerror = () => {
        finish(null);
      };
      worker.postMessage(request);
    } catch {
      finish(null);
    }
  }

  const deadline = setTimeout(() => {
    finish(null);
  }, DEADLINE_MS);
  queue.push(start);
  queueMicrotask(startQueuedJobs);
  return () => {
    finish(null, false);
  };
}
