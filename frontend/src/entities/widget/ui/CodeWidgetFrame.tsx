"use client";

import { useSyncExternalStore, type ReactNode } from "react";
import { useLocale } from "next-intl";
import type { CodeWidget } from "../model";
import {
  isWidgetProgram,
  WIDGET_PROGRAM_PREFIX,
} from "../model/widget-program";
import { getWidgetPreviewOrigin, isLoopbackHostname } from "../preview-config";
import { WidgetFrame } from "./WidgetFrame";
import { WidgetProgramPreview } from "./WidgetProgramPreview";

const emptyInputs = {};
const subscribe = () => () => {};
const getServerOrigin = () => null;

// Some previously generated responses omit the mode and use the schema default.
type CodeWidgetInputs = Omit<CodeWidget, "mode"> & {
  mode?: CodeWidget["mode"];
};

function getClientOrigin() {
  const app = window.location;
  if (!isLoopbackHostname(app.hostname)) return null;

  const origin = getWidgetPreviewOrigin();
  return origin === app.origin ? null : origin;
}

export function CodeWidgetFrame({
  widget,
  fallback,
}: {
  widget: CodeWidgetInputs;
  fallback: ReactNode;
}) {
  const locale = useLocale();
  const widgetsOrigin = useSyncExternalStore(
    subscribe,
    getClientOrigin,
    getServerOrigin
  );
  if (!widget.compiled_js?.trim() || !widgetsOrigin) return fallback;

  if (widget.compiled_js.startsWith(WIDGET_PROGRAM_PREFIX)) {
    if (!isWidgetProgram(widget.compiled_js)) return fallback;
    return (
      <WidgetProgramPreview
        key={widget.compiled_js}
        program={widget.compiled_js}
        title={widget.title}
        fallback={fallback}
      />
    );
  }

  return (
    <WidgetFrame
      widgetId={widget.widget_id}
      code={widget.compiled_js}
      params={widget.params ?? emptyInputs}
      mode={widget.mode ?? "steps"}
      labels={widget.labels ?? emptyInputs}
      locale={locale}
      theme="light"
      title={widget.title}
      widgetsOrigin={widgetsOrigin}
      fallback={fallback}
    />
  );
}
