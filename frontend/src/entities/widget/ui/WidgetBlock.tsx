"use client";

import type { ReactNode } from "react";
import { WidgetFrame, type WidgetFrameProps } from "./WidgetFrame";

/** The primitive renderer is supplied by the application when it is available. */
export type WidgetBlockProps =
  | ({ kind: "code" } & WidgetFrameProps)
  | { kind: "primitive"; primitive: ReactNode };

export function WidgetBlock(props: WidgetBlockProps) {
  if (props.kind === "primitive") return <>{props.primitive}</>;
  return <WidgetFrame {...props} />;
}
