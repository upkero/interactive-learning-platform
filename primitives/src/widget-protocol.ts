import type { Labels } from "./core/labels.js";

export const ALLOWED_WIDGET_IMPORTS = [
  "react",
  "react/jsx-runtime",
  "d3",
  "@grasp/primitives/ui",
] as const;

export type WidgetMode = "watch" | "steps" | "predict";
export type WidgetTheme = "light" | "dark";
export type ConnectMessage = { type: "grasp:connect" };
export type ConnectedMessage = { type: "grasp:connected" };

export function isConnectMessage(value: unknown): value is ConnectMessage {
  return record(value) && value.type === "grasp:connect";
}
export function isConnectedMessage(value: unknown): value is ConnectedMessage {
  return record(value) && value.type === "grasp:connected";
}

export type InitMessage = {
  type: "grasp:init";
  params: unknown;
  mode: WidgetMode;
  labels: Labels;
  theme: WidgetTheme;
  locale: string;
} & ({ code: string; program?: never } | { program: string; code?: never });
export interface UpdateMessage {
  type: "grasp:update";
  params: unknown;
  mode: WidgetMode;
  labels: Labels;
  locale: string;
}
export interface ThemeMessage {
  type: "grasp:theme";
  theme: WidgetTheme;
}
export type HostToWidget = InitMessage | UpdateMessage | ThemeMessage;
export type WidgetToHost =
  | { type: "grasp:ready" }
  | { type: "grasp:resize"; height: number }
  | { type: "grasp:error"; message: string }
  | { type: "grasp:state"; state: unknown };

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function theme(value: unknown): value is WidgetTheme {
  return value === "light" || value === "dark";
}
export function isHostToWidget(value: unknown): value is HostToWidget {
  if (!record(value)) return false;
  if (value.type === "grasp:theme") return theme(value.theme);
  if (value.type !== "grasp:init" && value.type !== "grasp:update")
    return false;
  return (
    (value.type === "grasp:update" ||
      (theme(value.theme) &&
        ((typeof value.code === "string" && !Object.hasOwn(value, "program")) ||
          (typeof value.program === "string" &&
            !Object.hasOwn(value, "code"))))) &&
    Object.hasOwn(value, "params") &&
    (value.mode === "watch" ||
      value.mode === "steps" ||
      value.mode === "predict") &&
    record(value.labels) &&
    Object.values(value.labels).every((label) => typeof label === "string") &&
    typeof value.locale === "string" &&
    value.locale.length > 0
  );
}
export function isWidgetToHost(value: unknown): value is WidgetToHost {
  if (!record(value)) return false;
  switch (value.type) {
    case "grasp:ready":
      return true;
    case "grasp:resize":
      return (
        typeof value.height === "number" &&
        Number.isFinite(value.height) &&
        value.height >= 0
      );
    case "grasp:error":
      return typeof value.message === "string";
    case "grasp:state":
      return Object.hasOwn(value, "state");
    default:
      return false;
  }
}
