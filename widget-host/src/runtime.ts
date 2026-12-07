import * as React from "react";
import * as jsxRuntime from "react/jsx-runtime";
import { createRoot } from "react-dom/client";
import * as d3 from "d3";
import * as ui from "@grasp/primitives/ui";
import "@grasp/primitives/tokens.css";
import { isConnectMessage, isHostToWidget, type InitMessage, type UpdateMessage, type WidgetToHost } from "@grasp/primitives/widget-protocol";
import programWorkerSource from "virtual:grasp-program-worker";
import { ProgramSession } from "./program-session";
import { ProgramView } from "./ProgramView";
import type { WidgetCommand } from "@grasp/primitives/widget-program";
import { ErrorBoundary } from "./ErrorBoundary";
import "./style.css";

Object.defineProperty(globalThis, "__GRASP_DEPS__", {
  value: Object.freeze({ react: React, "react/jsx-runtime": jsxRuntime, d3, "@grasp/primitives/ui": ui }),
  writable: false,
  configurable: false,
});

const runtimeConfig = (window as Window & { __GRASP_PARENT_ORIGINS__?: string }).__GRASP_PARENT_ORIGINS__;
const parentOrigins = new Set((runtimeConfig ?? import.meta.env.VITE_PARENT_ORIGINS ?? "").split(",").map((origin: string) => origin.trim()).filter(Boolean));
const harness = window.parent === window;
const outbox: WidgetToHost[] = [];
let parentPort: MessagePort | null = null;
let initialized = false;
let revision = 0;
let moduleUrl: string | null = null;
type WidgetComponent = React.ComponentType<{ params: unknown; mode: InitMessage["mode"]; labels: InitMessage["labels"]; onEvent: (state: unknown) => void }>;
let programSession: ProgramSession | null = null;
let widget: WidgetComponent | null = null;
let current: InitMessage | UpdateMessage | null = null;
const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("Missing widget root");
const container: HTMLElement = rootElement;
const root = createRoot(container);

function post(message: WidgetToHost): void {
  if (harness) outbox.push(message);
  else parentPort?.postMessage(message);
}
function fail(error: unknown): void {
  post({ type: "grasp:error", message: error instanceof Error ? error.message : String(error) });
}
function Ready({ generation }: { generation: number }): null {
  React.useEffect(() => {
    if (generation === revision) {
      scheduleResize();
      post({ type: "grasp:ready" });
    }
  }, [generation]);
  return null;
}
function renderWidget(): void {
  if (!widget || !current) return;
  document.documentElement.lang = current.locale;
  root.render(React.createElement(ErrorBoundary, { key: revision, onError: fail },
    React.createElement(React.Fragment, null,
      React.createElement(widget, { params: current.params, mode: current.mode, labels: current.labels, onEvent: (state: unknown) => post({ type: "grasp:state", state }) }),
      React.createElement(Ready, { generation: revision }))));
}
async function init(message: InitMessage): Promise<void> {
  const generation = ++revision;
  current = message;
  widget = null;
  programSession?.stop();
  programSession = null;
  document.documentElement.dataset.theme = message.theme;
  document.documentElement.lang = message.locale;
  if (moduleUrl) URL.revokeObjectURL(moduleUrl);
  if (message.program !== undefined) {
    try {
      const send = (command: WidgetCommand) => programSession?.send({ type: "dispatch", command });
      // WebKit can fetch a classic worker script after the constructor returns.
      // Keep the trusted bundle alive until the worker replies or the session stops.
      const workerUrl = URL.createObjectURL(new Blob([programWorkerSource], { type: "text/javascript" }));
      const releaseScript = () => URL.revokeObjectURL(workerUrl);
      let worker: Worker;
      try {
        worker = new Worker(workerUrl);
      } catch (error) {
        releaseScript();
        throw error;
      }
      programSession = new ProgramSession(worker, ({ model, events }) => {
        root.render(React.createElement(ErrorBoundary, { key: generation, onError: fail },
          React.createElement(React.Fragment, null,
            React.createElement(ProgramView, { model, send }),
            React.createElement(Ready, { generation }))));
        for (const event of events) post({ type: "grasp:state", state: event });
      }, fail, releaseScript);
      programSession.send({ type: "init", program: message.program, inputs: {
        params: message.params, labels: message.labels, mode: message.mode, locale: message.locale,
      } });
    } catch (error) {
      fail(error);
    }
    return;
  }
  if (!harness && import.meta.env.VITE_LEGACY_WIDGET_PREVIEW !== "true") {
    fail("Legacy widgets require a static preview");
    return;
  }
  const url = URL.createObjectURL(new Blob([message.code], { type: "text/javascript" }));
  moduleUrl = url;
  try {
    const module: { default?: unknown } = await import(/* @vite-ignore */ url);
    if (generation !== revision) return;
    if (typeof module.default !== "function") throw new Error("Widget module has no default component");
    widget = module.default as WidgetComponent;
    renderWidget();
  } catch (error) { if (generation === revision) fail(error); }
}
function update(message: UpdateMessage): void {
  current = message;
  document.documentElement.lang = message.locale;
  if (programSession) programSession.send({ type: "update", inputs: message });
  else renderWidget();
}
window.addEventListener("message", (event: MessageEvent<unknown>) => {
  if (harness || parentPort || event.source !== window.parent || !parentOrigins.has(event.origin) ||
      !isConnectMessage(event.data) || event.ports.length !== 1) return;
  const port = event.ports[0];
  parentPort = port;
  port.onmessage = (incoming: MessageEvent<unknown>) => {
    if (!isHostToWidget(incoming.data)) return;
    if (incoming.data.type === "grasp:init" && !initialized) {
      initialized = true;
      void init(incoming.data);
    } else if (incoming.data.type === "grasp:update" && initialized) {
      update(incoming.data);
    } else if (incoming.data.type === "grasp:theme" && initialized) {
      document.documentElement.dataset.theme = incoming.data.theme;
    }
  };
  port.postMessage({ type: "grasp:connected" });
});
window.addEventListener("pagehide", () => { programSession?.stop(); parentPort?.close(); parentPort = null; });
window.addEventListener("error", (event) => fail(event.error ?? event.message));
window.addEventListener("unhandledrejection", (event) => fail(event.reason));
let lastHeight = -1;
let resizeFrame = 0;
function scheduleResize(): void {
  if (resizeFrame) return;
  resizeFrame = requestAnimationFrame(() => {
    resizeFrame = 0;
    const height = Math.ceil(container.getBoundingClientRect().height);
    if ((harness || parentPort) && height !== lastHeight) { lastHeight = height; post({ type: "grasp:resize", height }); }
  });
}
new ResizeObserver(scheduleResize).observe(container);
if (harness) {
  Object.assign(window, { __graspHarness: { init: (message: unknown) => {
    if (isHostToWidget(message) && message.type === "grasp:init") return init(message);
  }, outbox } });
}
