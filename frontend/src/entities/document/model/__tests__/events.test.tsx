import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useEventStream } from "@/shared/lib/sse/useEventStream";
import { parseSseEvent } from "../events";

it("ignores an unknown terminal payload before delivering a valid stage and closing on a valid terminal event", () => {
  const stream = new EventTarget();
  const close = vi.fn();
  const onEvent = vi.fn();
  vi.stubGlobal(
    "EventSource",
    class {
      addEventListener = stream.addEventListener.bind(stream);
      close = close;
    }
  );
  try {
    const { result, unmount } = renderHook(() =>
      useEventStream({
        url: "/api/v1/documents/1/events",
        parse: parseSseEvent,
        onEvent,
      })
    );
    function emit(event: string, type: string, lastEventId: string) {
      stream.dispatchEvent(
        new MessageEvent(event, {
          data: JSON.stringify({
            type,
            message: type,
            ts: "2026-01-01T00:00:00Z",
          }),
          lastEventId,
        })
      );
    }

    act(() => {
      emit("document_done", "unknown", "1-0");
    });
    expect(close).not.toHaveBeenCalled();
    expect(result.current.lastEventId).toBeNull();

    act(() => {
      emit("stage", "stage", "2-0");
      emit("document_done", "document_done", "3-0");
    });
    expect(onEvent).toHaveBeenCalledTimes(2);
    expect(onEvent).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({ event: "stage", id: "2-0" })
    );
    expect(onEvent).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({ event: "document_done", id: "3-0" })
    );
    expect(result.current.status).toBe("closed");
    expect(close).toHaveBeenCalledTimes(1);
    unmount();
  } finally {
    vi.unstubAllGlobals();
  }
});
