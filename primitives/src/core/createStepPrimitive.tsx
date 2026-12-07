import { z } from "zod";
import { assertConstraints, type Constraints } from "./constraints";
import { useMemo, type ComponentType } from "react";
import { PrimitiveShell } from "./PrimitiveShell";
import {
  MVP_MODES,
  type Frame,
  type SceneProps,
  type Mode,
  type PrimitiveProps,
} from "./types";
import { t } from "./labels";
import { stableStringify } from "./serialization";

export function createStepPrimitive<Params, F extends Frame>(config: {
  buildFrames: (params: Params) => readonly F[];
  Scene: ComponentType<SceneProps<Params, F>>;
  modes?: readonly Mode[];
  paramsSchema?: z.ZodType<Params>;
}) {
  return function StepPrimitive({
    params,
    mode,
    labels,
    onEvent,
  }: PrimitiveProps<Params>) {
    const paramsKey = stableStringify(params);
    const result = useMemo(() => {
      try {
        const normalized = config.paramsSchema
          ? config.paramsSchema.parse(params)
          : params;
        const spec = config.paramsSchema?.meta()?.["x-grasp-constraints"] as
          Constraints | undefined;
        if (spec) assertConstraints(normalized, spec);
        return { frames: config.buildFrames(normalized), params: normalized };
      } catch (error) {
        if (
          import.meta.env?.DEV ||
          (typeof process !== "undefined" &&
            process.env.NODE_ENV === "development")
        )
          console.error("Failed to build primitive frames", error);
        return { frames: null, error };
      }
      // JSON-equivalent params intentionally share frame data and session identity.
    }, [paramsKey]);
    if (!result.frames)
      return (
        <div role="alert">
          <p>
            {t(
              labels,
              result.error instanceof z.ZodError
                ? "common.invalidParams"
                : "common.invalidFrames"
            )}
          </p>
          {result.error instanceof z.ZodError && (
            <ul>
              {result.error.issues.map((issue, index) => (
                <li key={index}>
                  {issue.path.join(".") || "params"}: {issue.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      );
    // A new configuration starts a fresh session. Locale/theme changes keep progress.
    return (
      <PrimitiveShell
        key={`${mode}:${paramsKey}`}
        frames={result.frames}
        labels={labels}
        mode={mode}
        modes={config.modes ?? MVP_MODES}
        onEvent={onEvent}
        renderFrame={(frame, index, sceneLabels) => (
          <config.Scene
            frame={frame}
            index={index}
            mode={mode}
            labels={sceneLabels}
            params={result.params!}
          />
        )}
      />
    );
  };
}
