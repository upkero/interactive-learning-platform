import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { primitiveRegistry } from "../../registry";
import en from "../../i18n/en.json";
import ru from "../../i18n/ru.json";
import { buildFrames as arrayFrames } from "../array-ops/frames";
import { buildFrames as graphFrames } from "../graph-messages/frames";
import { buildFrames as stateFrames } from "../state-machine/frames";
import { buildFrames as timelineFrames } from "../lane-timeline/frames";
import { buildFrames as plotFrames } from "../param-plot/frames";
import { buildFrames as treeFrames } from "../tree-ops/frames";
import type { Frame } from "../../core/types";
afterEach(cleanup);
for (const def of primitiveRegistry)
  for (const example of def.examples)
    for (const mode of def.modes)
      it(`${def.id}/${example.name}/${mode} renders with both dictionaries`, () => {
        const C = def.component,
          params = example.params;
        for (const labels of [en, ru]) {
          render(<C params={params} mode={mode} labels={labels} />);
          expect(screen.getByRole("img")).toHaveAccessibleName();
          expect(screen.queryByRole("alert")).not.toBeInTheDocument();
          const svg = screen.getByRole("img");
          expect(svg.outerHTML).not.toMatch(/NaN|Infinity|undefined/);
          cleanup();
        }
      });
it("all generated captions, questions and options are translated; budget is enforced", () => {
  const builders = {
    "array-ops": arrayFrames,
    "graph-messages": graphFrames,
    "state-machine": stateFrames,
    "lane-timeline": timelineFrames,
    "param-plot": plotFrames,
    "tree-ops": treeFrames,
  };
  for (const def of primitiveRegistry)
    for (const example of def.examples) {
      // Dispatch by id so registry sorting cannot silently select a different builder.
      const frames = builders[def.id as keyof typeof builders](
        def.paramsSchema.parse(example.params)
      ) as Frame[];
      expect(frames.length).toBeLessThanOrEqual(200);
      for (const frame of frames) {
        const keys = [
          frame.captionKey,
          ...(frame.question
            ? [
                frame.question.promptKey,
                frame.question.explanationKey!,
                ...frame.question.options.map((o) => o.labelKey),
              ]
            : []),
        ];
        for (const k of keys)
          for (const labels of [en, ru])
            expect(Object.hasOwn(labels, k)).toBe(true);
      }
    }
});
