import { createRoot } from "react-dom/client";
import { Profiler, version as reactVersion } from "react";
import { primitiveRegistry } from "../src/registry";
import {
  Maximum as array,
  MaximumBinarySearch as binarySearch,
} from "../src/primitives/array-ops/Primitive.stories";
import { Maximum as graph } from "../src/primitives/graph-messages/Primitive.stories";
import en from "../src/i18n/en.json";
import "../src/tokens/tokens.css";
const query = new URLSearchParams(window.parent.location.search);
const id = query.get("primitive");
const scenario =
  id === "graph-messages"
    ? graph
    : query.get("scenario") === "binary-search"
      ? binarySearch
      : array;
// Used only by the instrumentation regression: add work inside the commit
// callback to demonstrate that the native interval measures layout work.
const commitProbe = query.has("commitProbe");
const definition = primitiveRegistry.find((item) => item.id === id)!;
const Component = definition.component;
createRoot(document.getElementById("root")!).render(
  <div
    data-theme="light"
    style={{ width: 800, padding: 16, boxSizing: "border-box" }}
  >
    <Profiler
      id={id!}
      onRender={(
        _id,
        phase,
        actualDurationMs,
        baseDurationMs,
        startTime,
        commitTime
      ) => {
        window.parent.dispatchEvent(
          new CustomEvent("grasp:react-render", {
            detail: {
              phase,
              actualDurationMs,
              baseDurationMs,
              startTime,
              commitTime,
              reactVersion,
            },
          })
        );
        if (commitProbe) {
          const until = performance.now() + 24;
          while (performance.now() < until) {
            /* deliberate layout-phase probe */
          }
        }
      }}
    >
      <Component params={scenario.args!.params} mode="steps" labels={en} />
    </Profiler>
  </div>
);
