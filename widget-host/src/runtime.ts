import * as React from "react";
import * as jsxRuntime from "react/jsx-runtime";
import { createRoot } from "react-dom/client";
import * as d3 from "d3";
import * as ui from "@grasp/primitives/ui";
import "@grasp/primitives/tokens.css";
import { isHostToWidget, type InitMessage, type WidgetToHost } from "@grasp/primitives/widget-protocol";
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
let parentOrigin: string | null = null;
let revision = 0;
let moduleUrl: string | null = null;
const container = document.getElementById("root");
if (!container) throw new Error("Missing widget root");
const root = createRoot(container);

function post(message: WidgetToHost): void {
  if (harness) outbox.push(message);
  else if (parentOrigin) window.parent.postMessage(message, parentOrigin);
}
function fail(error: unknown): void {
  post({ type: "grasp:error", message: error instanceof Error ? error.message : String(error) });
}
function Ready({ generation }: { generation: number }): null {
  React.useEffect(() => { if (generation === revision) post({ type: "grasp:ready" }); }, [generation]);
  return null;
}
async function init(message: InitMessage): Promise<void> {
  const generation = ++revision;
  document.documentElement.dataset.theme = message.theme;
  document.documentElement.lang = message.locale;
  if (moduleUrl) URL.revokeObjectURL(moduleUrl);
  const url = URL.createObjectURL(new Blob([message.code], { type: "text/javascript" }));
  moduleUrl = url;
  try {
    const module: { default?: unknown } = await import(/* @vite-ignore */ url);
    if (generation !== revision) return;
    if (typeof module.default !== "function") throw new Error("Widget module has no default component");
    const Widget = module.default as React.ComponentType<{ params: unknown; mode: InitMessage["mode"]; labels: InitMessage["labels"]; onEvent: (state: unknown) => void }>;
    root.render(React.createElement(ErrorBoundary, { key: generation, onError: fail },
      React.createElement(React.Fragment, null,
        React.createElement(Widget, { params: message.params, mode: message.mode, labels: message.labels, onEvent: (state: unknown) => post({ type: "grasp:state", state }) }),
        React.createElement(Ready, { generation }))));
  } catch (error) { if (generation === revision) fail(error); }
}
window.addEventListener("message", (event: MessageEvent<unknown>) => {
  if (harness || event.source !== window.parent || !parentOrigins.has(event.origin) || !isHostToWidget(event.data)) return;
  if (event.data.type === "grasp:init") {
    if (parentOrigin !== null && parentOrigin !== event.origin) return;
    parentOrigin = event.origin;
    void init(event.data);
  } else if (parentOrigin === event.origin) document.documentElement.dataset.theme = event.data.theme;
});
window.addEventListener("error", (event) => fail(event.error ?? event.message));
window.addEventListener("unhandledrejection", (event) => fail(event.reason));
let lastHeight = -1;
let resizeFrame = 0;
new ResizeObserver(() => {
  if (resizeFrame) return;
  resizeFrame = requestAnimationFrame(() => {
    resizeFrame = 0;
    const height = Math.ceil(container.getBoundingClientRect().height);
    if (height !== lastHeight) { lastHeight = height; post({ type: "grasp:resize", height }); }
  });
}).observe(container);
if (harness) {
  Object.assign(window, { __graspHarness: { init: (message: unknown) => {
    if (isHostToWidget(message) && message.type === "grasp:init") return init(message);
  }, outbox } });
}
