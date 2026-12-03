import { createRoot } from "react-dom/client";
import { Profiler } from "react";
import { primitiveRegistry } from "../src/registry";
import { Maximum as array } from "../src/primitives/array-ops/Primitive.stories";
import { Maximum as graph } from "../src/primitives/graph-messages/Primitive.stories";
import en from "../src/i18n/en.json";
import "../src/tokens/tokens.css";
const id = new URLSearchParams(window.parent.location.search).get("primitive");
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
      ) =>
        window.parent.dispatchEvent(
          new CustomEvent("grasp:react-render", {
            detail: {
              phase,
              actualDurationMs,
              baseDurationMs,
              startTime,
              commitTime,
            },
          })
        )
      }
    >
      <Component
        params={(id === "array-ops" ? array : graph).args!.params}
        mode="steps"
        labels={en}
      />
    </Profiler>
  </div>
);
