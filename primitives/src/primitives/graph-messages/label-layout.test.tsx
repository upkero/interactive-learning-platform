import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { graphMessages } from "./index";
import { paramsSchema } from "./schema";
import { buildFrames } from "./frames";
import { needsLabelKey } from "./label-layout";
import { boundaryLabels } from "./label-fixtures";
import en from "../../i18n/en.json";
import ru from "../../i18n/ru.json";
afterEach(cleanup);
for (const example of graphMessages.examples)
  it(`keeps safe ${example.name} labels inline`, () => {
    const frames = buildFrames(paramsSchema.parse(example.params));
    expect(needsLabelKey(frames[0].nodes)).toBe(false);
  });
for (const [count, unicode] of [
  [2, false],
  [8, false],
  [8, true],
] as const)
  it(`preserves full boundary labels for ${count} nodes, unicode=${unicode}`, () => {
    const params = boundaryLabels(count, unicode);
    expect(paramsSchema.safeParse(params).success).toBe(true);
    const frame = buildFrames(paramsSchema.parse(params))[0];
    expect(needsLabelKey(frame.nodes)).toBe(true);
    for (const labels of [en, ru]) {
      const C = graphMessages.component;
      const { container } = render(
        <C params={paramsSchema.parse(params)} mode="steps" labels={labels} />
      );
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      expect(
        Array.from(
          container.querySelectorAll("[data-full-node-id]"),
          (el) => el.textContent
        )
      ).toEqual(params.nodes.map((node) => node.id));
      expect(
        Array.from(
          container.querySelectorAll("[data-full-node-name]"),
          (el) => el.textContent
        )
      ).toEqual(params.nodes.map((node) => node.label));
      expect(
        Array.from(
          screen.getByRole("img").querySelectorAll("text"),
          (el) => el.textContent
        )
      ).toEqual(params.nodes.map((_, i) => String(i + 1)));
      cleanup();
    }
  });
it("uses a key for colliding captions, oversized ids and explicit line breaks", () => {
  expect(needsLabelKey([{ id: "A", label: "Клиент", x: 100, y: 120 }])).toBe(
    true
  );
  expect(
    needsLabelKey([{ id: "A", label: "W".repeat(32), x: 100, y: 120 }])
  ).toBe(true);
  expect(
    needsLabelKey([{ id: "A", label: "W".repeat(32), x: 400, y: 120 }])
  ).toBe(true);
  expect(
    needsLabelKey([
      { id: "A", label: "WWWWWW", x: 200, y: 120 },
      { id: "B", label: "WWWWWW", x: 250, y: 120 },
    ])
  ).toBe(true);
  expect(needsLabelKey([{ id: "LongId", label: "A", x: 100, y: 120 }])).toBe(
    true
  );
  expect(needsLabelKey([{ id: "A", label: "a\nb", x: 100, y: 120 }])).toBe(
    true
  );
});
