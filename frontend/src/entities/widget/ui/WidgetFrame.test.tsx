import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WidgetFrame, type WidgetFrameProps } from "./WidgetFrame";
import { WidgetBlock } from "./WidgetBlock";

const props: WidgetFrameProps = {
  widgetId: "widget-1", code: "export default () => null", params: {}, mode: "watch",
  labels: {}, theme: "light", locale: "en", widgetsOrigin: "https://widgets.example.com",
  title: "Widget", fallback: <span>Unavailable</span>,
};

class FakePort {
  onmessage: ((event: MessageEvent<unknown>) => void) | null = null;
  postMessage = vi.fn();
  close = vi.fn();
  receive(data: unknown) { act(() => this.onmessage?.(new MessageEvent("message", { data }))); }
}
class FakeChannel {
  port1 = new FakePort();
  port2 = new FakePort();
  constructor() { channels.push(this); }
}
let channels: FakeChannel[] = [];
function port() { return channels.at(-1)!.port1; }
function connect() { port().receive({ type: "grasp:connected" }); }

describe("WidgetFrame", () => {
  beforeEach(() => {
    channels = [];
    vi.stubGlobal("MessageChannel", FakeChannel);
    vi.useFakeTimers();
    vi.spyOn(console, "error").mockImplementation(() => {});
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });

  it("sends no data before a channel handshake and validates port messages", () => {
    const onState = vi.fn();
    render(<WidgetFrame {...props} onState={onState} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    const post = vi.spyOn(frame.contentWindow!, "postMessage");
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
    fireEvent.load(frame);
    expect(post).toHaveBeenCalledWith({ type: "grasp:connect" }, "*", [channels[0].port2]);
    port().receive({ type: "grasp:ready" });
    expect(port().postMessage).not.toHaveBeenCalled();
    window.dispatchEvent(new MessageEvent("message", { source: frame.contentWindow, data: { type: "grasp:connected" } }));
    expect(port().postMessage).not.toHaveBeenCalled();
    connect();
    expect(port().postMessage).toHaveBeenCalledWith(expect.objectContaining({ type: "grasp:init", code: props.code }));
    port().receive({ type: "grasp:resize", height: "900" });
    expect(frame.style.height).toBe("240px");
    port().receive({ type: "grasp:resize", height: 4000 });
    expect(frame.style.height).toBe("2000px");
    port().receive({ type: "grasp:resize", height: 4 });
    expect(frame.style.height).toBe("80px");
    port().receive({ type: "grasp:state", state: { step: 1 } });
    expect(onState).toHaveBeenCalledWith({ step: 1 });
    port().receive({ type: "grasp:ready" });
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByTitle("Widget")).toBeTruthy();
  });

  it("changes theme over the port without reload", () => {
    const view = render(<WidgetFrame {...props} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    fireEvent.load(frame); connect(); port().receive({ type: "grasp:ready" });
    port().postMessage.mockClear();
    view.rerender(<WidgetFrame {...props} theme="dark" />);
    expect(screen.getByTitle("Widget")).toBe(frame);
    expect(port().postMessage).toHaveBeenCalledWith({ type: "grasp:theme", theme: "dark" });
  });

  it("closes the port and shows fallback without displaying an untrusted error", () => {
    render(<WidgetFrame {...props} />);
    fireEvent.load(screen.getByTitle("Widget")); connect();
    port().receive({ type: "grasp:error", message: "untrusted secret" });
    expect(port().close).toHaveBeenCalled();
    expect(screen.getByText("Unavailable")).toBeTruthy();
    expect(screen.queryByText("untrusted secret")).toBeNull();
    expect(console.error).toHaveBeenCalledWith("widget.error", { widgetId: "widget-1", message: "untrusted secret" });
  });

  it("times out and closes the port if the handshake never arrives", () => {
    render(<WidgetFrame {...props} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    act(() => vi.advanceTimersByTime(4000));
    expect(screen.getByTitle("Widget")).toBe(frame);
    fireEvent.load(frame);
    act(() => vi.advanceTimersByTime(5000));
    expect(port().close).toHaveBeenCalled();
    expect(screen.getByText("Unavailable")).toBeTruthy();
  });

  it("falls back if the iframe never loads", () => {
    render(<WidgetFrame {...props} />);
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByText("Unavailable")).toBeTruthy();
  });

  it("falls back and closes the channel if init cannot be cloned", () => {
    render(<WidgetFrame {...props} params={{ callback: () => {} }} />);
    fireEvent.load(screen.getByTitle("Widget"));
    port().postMessage.mockImplementationOnce(() => { throw new DOMException("Cannot clone", "DataCloneError"); });
    connect();
    expect(screen.getByText("Unavailable")).toBeTruthy();
    expect(port().close).toHaveBeenCalled();
    expect(console.error).toHaveBeenCalledWith("widget.error", {
      widgetId: "widget-1", message: "Widget initialization could not be sent",
    });
  });

  it("gives the widget five full seconds after a delayed handshake", () => {
    render(<WidgetFrame {...props} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    fireEvent.load(frame);
    act(() => vi.advanceTimersByTime(4000));
    connect();
    act(() => vi.advanceTimersByTime(4000));
    expect(screen.getByTitle("Widget")).toBe(frame);
    port().receive({ type: "grasp:ready" });
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByTitle("Widget")).toBe(frame);
  });

  it("closes the port on a second load and ignores late handshake and state", () => {
    const onState = vi.fn();
    render(<WidgetFrame {...props} onState={onState} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    fireEvent.load(frame);
    fireEvent.load(frame);
    expect(port().close).toHaveBeenCalled();
    connect(); port().receive({ type: "grasp:state", state: "injected" });
    expect(port().postMessage).not.toHaveBeenCalled();
    expect(onState).not.toHaveBeenCalled();
    expect(screen.getByText("Unavailable")).toBeTruthy();
  });

  it("updates immutable inputs by identity over the same port", () => {
    const view = render(<WidgetFrame {...props} />);
    const frame = screen.getByTitle("Widget") as HTMLIFrameElement;
    fireEvent.load(frame); connect(); port().receive({ type: "grasp:ready" });
    const original = port();
    original.postMessage.mockClear();
    const inputs = { params: { nested: 1 }, mode: "steps", labels: { next: "Next" }, locale: "ru" } as const;
    view.rerender(<WidgetFrame {...props} {...inputs} />);
    expect(screen.getByTitle("Widget")).toBe(frame);
    expect(original.postMessage).toHaveBeenCalledWith({ type: "grasp:update", ...inputs });
    original.postMessage.mockClear();
    view.rerender(<WidgetFrame {...props} {...inputs} title="Updated title" />);
    expect(original.postMessage).not.toHaveBeenCalled();
    view.rerender(<WidgetFrame {...props} {...inputs} params={{ nested: 1 }} />);
    expect(original.postMessage).toHaveBeenCalledWith({ type: "grasp:update", ...inputs });
    expect(screen.getByTitle("Widget")).toBe(frame);
  });

  it("distinguishes negative and positive zero as params", () => {
    const view = render(<WidgetFrame {...props} params={-0} />);
    const frame = screen.getByTitle("Widget");
    fireEvent.load(frame); connect();
    const original = port();
    original.postMessage.mockClear();

    view.rerender(<WidgetFrame {...props} params={0} />);

    expect(screen.getByTitle("Widget")).toBe(frame);
    expect(original.postMessage).toHaveBeenCalledOnce();
    const [update] = original.postMessage.mock.calls[0];
    expect(update.type).toBe("grasp:update");
    expect(update.params).toBe(0);
  });

  it.each([
    { code: "export default () => 1" },
    { widgetId: "another" },
    { widgetsOrigin: "https://other.example.com" },
  ])("creates a new context for identity changes: %j", (change) => {
    const onState = vi.fn();
    const view = render(<WidgetFrame {...props} onState={onState} />);
    const first = screen.getByTitle("Widget");
    fireEvent.load(first); connect();
    const oldPort = port();
    view.rerender(<WidgetFrame {...props} {...change} onState={onState} />);
    expect(oldPort.close).toHaveBeenCalled();
    expect(screen.getByTitle("Widget")).not.toBe(first);
    oldPort.receive({ type: "grasp:state", state: "stale state" });
    expect(onState).not.toHaveBeenCalled();
  });

  it("uses latest data when props change before handshake", () => {
    const view = render(<WidgetFrame {...props} />);
    fireEvent.load(screen.getByTitle("Widget"));
    view.rerender(<WidgetFrame {...props} params={{ value: "latest" }} locale="ru" />);
    connect();
    expect(port().postMessage).toHaveBeenCalledWith(expect.objectContaining({ type: "grasp:init", params: { value: "latest" }, locale: "ru" }));
  });

  it("falls back when updated data cannot be cloned", () => {
    const view = render(<WidgetFrame {...props} />);
    fireEvent.load(screen.getByTitle("Widget")); connect();
    port().postMessage.mockImplementationOnce(() => { throw new DOMException("Cannot clone", "DataCloneError"); });
    view.rerender(<WidgetFrame {...props} params={{ fn: () => {} }} />);
    expect(port().close).toHaveBeenCalled();
    expect(screen.getByText("Unavailable")).toBeTruthy();
  });

  it("renders the primitive supplied by the application", () => {
    render(<WidgetBlock kind="primitive" primitive={<span>Primitive</span>} />);
    expect(screen.getByText("Primitive")).toBeTruthy();
  });
});
