import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WidgetFrame, type WidgetFrameProps } from "./WidgetFrame";
import { WidgetBlock } from "./WidgetBlock";

const props: WidgetFrameProps = {
  widgetId: "widget-1", code: "export default () => null", params: {}, mode: "watch",
  labels: {}, theme: "light", locale: "en", widgetsOrigin: "https://widgets.example.com",
  title: "Widget", fallback: <span>Unavailable</span>,
};

function send(frame: HTMLIFrameElement, data: unknown, source: MessageEventSource | null = frame.contentWindow) {
  act(() => window.dispatchEvent(new MessageEvent("message", { source, data })));
}

describe("WidgetFrame", () => {
  beforeEach(() => { vi.useFakeTimers(); vi.spyOn(console, "error").mockImplementation(() => {}); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

  it("initializes after load and accepts only valid messages from the iframe", () => {
    const onState = vi.fn();
    render(<WidgetFrame {...props} onState={onState} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    const post = vi.spyOn(frame.contentWindow!, "postMessage");
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
    fireEvent.load(frame);
    expect(post).toHaveBeenCalledWith(expect.objectContaining({ type: "grasp:init", code: props.code }), "*");
    send(frame, { type: "grasp:resize", height: 900 }, window);
    expect(frame.style.height).toBe("240px");
    send(frame, { type: "grasp:resize", height: "900" });
    expect(frame.style.height).toBe("240px");
    send(frame, { type: "grasp:resize", height: 4000 });
    expect(frame.style.height).toBe("2000px");
    send(frame, { type: "grasp:resize", height: 4 });
    expect(frame.style.height).toBe("80px");
    send(frame, { type: "grasp:state", state: { step: 1 } });
    expect(onState).toHaveBeenCalledWith({ step: 1 });
    send(frame, { type: "grasp:ready" });
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByTitle("Widget")).toBeTruthy();
  });

  it("changes theme without reloading or reinitializing", () => {
    const view = render(<WidgetFrame {...props} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    const post = vi.spyOn(frame.contentWindow!, "postMessage");
    fireEvent.load(frame);
    send(frame, { type: "grasp:ready" });
    post.mockClear();
    view.rerender(<WidgetFrame {...props} theme="dark" />);
    expect(screen.getByTitle("Widget")).toBe(frame);
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith({ type: "grasp:theme", theme: "dark" }, "*");
  });

  it("shows fallback on error without displaying the untrusted message", () => {
    render(<WidgetFrame {...props} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    fireEvent.load(frame);
    send(frame, { type: "grasp:error", message: "untrusted secret" });
    expect(screen.getByText("Unavailable")).toBeTruthy();
    expect(screen.queryByText("untrusted secret")).toBeNull();
    expect(console.error).toHaveBeenCalledWith("widget.error", { widgetId: "widget-1", message: "untrusted secret" });
  });

  it("starts the timeout after init and falls back when ready never arrives", () => {
    render(<WidgetFrame {...props} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    act(() => vi.advanceTimersByTime(6000));
    expect(screen.getByTitle("Widget")).toBe(frame);
    fireEvent.load(frame);
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByText("Unavailable")).toBeTruthy();
  });

  it("fails closed on a second load and ignores messages from the old window", () => {
    const onState = vi.fn();
    render(<WidgetFrame {...props} onState={onState} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    const post = vi.spyOn(frame.contentWindow!, "postMessage");
    const oldWindow = frame.contentWindow;
    fireEvent.load(frame);
    send(frame, { type: "grasp:ready" });
    post.mockClear();
    fireEvent.load(frame);
    expect(screen.getByText("Unavailable")).toBeTruthy();
    expect(post).not.toHaveBeenCalled();
    send(frame, { type: "grasp:state", state: "injected" }, oldWindow);
    expect(onState).not.toHaveBeenCalled();
  });

  it("uses a fresh iframe for changed content even before a navigation completes", () => {
    const view = render(<WidgetFrame {...props} />);
    const oldFrame = screen.getByTitle("Widget") as HTMLIFrameElement;
    const oldPost = vi.spyOn(oldFrame.contentWindow!, "postMessage");
    fireEvent.load(oldFrame);
    oldPost.mockClear();
    view.rerender(<WidgetFrame {...props} params={{ confidential: "new" }} />);
    const newFrame = screen.getByTitle("Widget") as HTMLIFrameElement;
    expect(newFrame).not.toBe(oldFrame);
    expect(oldPost).not.toHaveBeenCalled();
    const newPost = vi.spyOn(newFrame.contentWindow!, "postMessage");
    fireEvent.load(newFrame);
    expect(newPost).toHaveBeenCalledWith(expect.objectContaining({ params: { confidential: "new" } }), "*");
  });

  it("preserves the iframe for equivalent data and replaces it for nested changes", () => {
    const view = render(<WidgetFrame {...props} params={{ group: { value: 1 }, items: [1, 2] }} labels={{ b: "B", a: "A" }} />);
    const first = screen.getByTitle("Widget") as HTMLIFrameElement;
    fireEvent.load(first);
    send(first, { type: "grasp:ready" });
    const post = vi.spyOn(first.contentWindow!, "postMessage");
    view.rerender(<WidgetFrame {...props} params={{ items: [1, 2], group: { value: 1 } }} labels={{ a: "A", b: "B" }} />);
    expect(screen.getByTitle("Widget")).toBe(first);
    expect(post).not.toHaveBeenCalled();
    view.rerender(<WidgetFrame {...props} params={{ items: [1, 2], group: { value: 2 } }} labels={{ a: "A", b: "B" }} />);
    expect(screen.getByTitle("Widget")).not.toBe(first);
  });

  it("renders the primitive supplied by the application", () => {
    render(<WidgetBlock kind="primitive" primitive={<span>Primitive</span>} />);
    expect(screen.getByText("Primitive")).toBeTruthy();
  });
});
