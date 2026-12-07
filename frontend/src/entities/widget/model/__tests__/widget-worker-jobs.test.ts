import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { requestWidgetScreen } from "../widget-worker-jobs";
import type { WidgetScreen } from "../widget-program";

const request = { program: "test", screen: 0 };
const screen: WidgetScreen = { text: ["Ready"], actions: [] };
const workers: FakeWorker[] = [];

class FakeWorker {
  onmessage?: (event: MessageEvent<WidgetScreen | null>) => void;
  postMessage = vi.fn();
  terminate = vi.fn();

  constructor() {
    workers.push(this);
  }

  respond(result: WidgetScreen): void {
    this.onmessage?.(new MessageEvent("message", { data: result }));
  }
}

beforeEach(() => {
  workers.length = 0;
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.stubGlobal("Worker", FakeWorker);
});

afterEach(async () => {
  vi.runOnlyPendingTimers();
  await Promise.resolve();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("requestWidgetScreen", () => {
  it("limits simultaneous workers and releases capacity after a reply", async () => {
    const receive = vi.fn();
    const queued = vi.fn();
    requestWidgetScreen(request, receive);
    requestWidgetScreen(request, vi.fn());
    requestWidgetScreen(request, queued);
    await Promise.resolve();
    expect(workers).toHaveLength(2);

    workers[0].respond(screen);
    await Promise.resolve();
    expect(receive).toHaveBeenCalledWith(screen);
    expect(workers[0].terminate).toHaveBeenCalledOnce();
    expect(workers).toHaveLength(3);
    expect(workers[2].postMessage).toHaveBeenCalledWith(request);
  });

  it("counts time spent waiting and terminates expired work", async () => {
    requestWidgetScreen(request, vi.fn());
    requestWidgetScreen(request, vi.fn());
    const queued = vi.fn();
    requestWidgetScreen(request, queued);
    await Promise.resolve();
    vi.advanceTimersByTime(4_500);
    await Promise.resolve();
    expect(queued).toHaveBeenCalledExactlyOnceWith(null);
    expect(workers).toHaveLength(2);
    expect(workers[0].terminate).toHaveBeenCalledOnce();
    expect(workers[1].terminate).toHaveBeenCalledOnce();
  });

  it("ignores a reply that arrives after cancellation", async () => {
    const receive = vi.fn();
    const cancel = requestWidgetScreen(request, receive);
    await Promise.resolve();
    cancel();
    workers[0].respond(screen);
    expect(receive).not.toHaveBeenCalled();
    expect(workers[0].terminate).toHaveBeenCalledOnce();
  });

  it("rejects an overdue reply while the timeout callback is delayed", async () => {
    const now = vi.spyOn(performance, "now").mockReturnValue(0);
    const receive = vi.fn();
    requestWidgetScreen(request, receive);
    await Promise.resolve();
    now.mockReturnValue(4_501);
    workers[0].respond(screen);
    expect(receive).toHaveBeenCalledExactlyOnceWith(null);
    expect(workers[0].terminate).toHaveBeenCalledOnce();
  });
});
