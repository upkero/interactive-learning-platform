"use client";

import { useMemo, useSyncExternalStore, type ReactNode } from "react";
import { useLocale } from "next-intl";
import type { CodeWidget } from "../model";
import {
  isWidgetProgram,
  WIDGET_PROGRAM_PREFIX,
} from "../model/widget-program";
import { getWidgetPreviewOrigin, isLoopbackHostname } from "../preview-config";
import { WidgetFrame } from "./WidgetFrame";
import { useWidgetFrameSettings } from "./WidgetFrameSettings";
import { WidgetProgramPreview } from "./WidgetProgramPreview";

const emptyInputs = {};
const subscribe = () => () => {};
const getServerOrigin = () => null;
const MAX_PROGRAM_BYTES = 32 * 1024;

// Some previously generated responses omit the mode and use the schema default.
type CodeWidgetInputs = Omit<CodeWidget, "mode"> & {
  mode?: CodeWidget["mode"];
};

function getClientOrigin() {
  return window.location.origin;
}

function getPreviewOrigin(appOrigin: string | null) {
  if (!appOrigin || !isLoopbackHostname(new URL(appOrigin).hostname))
    return null;
  const previewOrigin = getWidgetPreviewOrigin();
  return previewOrigin === appOrigin ? null : previewOrigin;
}

function serializedProgram(
  program: CodeWidget["widget_program"]
): string | null {
  if (!program || Array.isArray(program) || program.version !== 2) return null;
  try {
    const data = JSON.stringify(program);
    if (
      data &&
      data.length <= MAX_PROGRAM_BYTES &&
      new TextEncoder().encode(data).length <= MAX_PROGRAM_BYTES
    )
      return data;
  } catch {
    // The host rejects invalid JSON, and the viewer can show the fallback.
  }
  return null;
}

export function CodeWidgetFrame({
  widget,
  fallback,
}: {
  widget: CodeWidgetInputs;
  fallback: ReactNode;
}) {
  const locale = useLocale();
  const { productionOrigin, theme } = useWidgetFrameSettings();
  const appOrigin = useSyncExternalStore(
    subscribe,
    getClientOrigin,
    getServerOrigin
  );
  const previewOrigin = getPreviewOrigin(appOrigin);
  const program = useMemo(
    () => serializedProgram(widget.widget_program),
    [widget.widget_program]
  );
  const frameInputs = {
    widgetId: widget.widget_id,
    params: widget.params ?? emptyInputs,
    mode: widget.mode ?? "steps",
    labels: widget.labels ?? emptyInputs,
    locale,
    theme,
    title: widget.title,
    fallback,
  } as const;

  const legacyFormat = widget.format == null || widget.format === "react-esm";
  if (widget.format === "grasp-json") {
    const widgetsOrigin = productionOrigin ?? previewOrigin;
    if (
      !appOrigin ||
      !widgetsOrigin ||
      widgetsOrigin === appOrigin ||
      widget.format_version !== 2 ||
      widget.compiled_js != null ||
      !program
    )
      return fallback;
    return (
      <WidgetFrame
        {...frameInputs}
        program={program}
        widgetsOrigin={widgetsOrigin}
      />
    );
  }

  if (
    !previewOrigin ||
    !legacyFormat ||
    (widget.format_version != null && widget.format_version !== 1) ||
    widget.widget_program != null ||
    !widget.compiled_js?.trim()
  )
    return fallback;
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
      {...frameInputs}
      code={widget.compiled_js}
      widgetsOrigin={previewOrigin}
    />
  );
}
