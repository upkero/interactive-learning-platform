import { describe, expect, it } from "vitest";
import { readWidgetScreen, WIDGET_PROGRAM_PREFIX } from "../widget-program";

const program = (screens: unknown) =>
  WIDGET_PROGRAM_PREFIX + JSON.stringify({ screens });

describe("readWidgetScreen", () => {
  it("returns plain text and navigation through the bounded screen model", () => {
    const screens = [
      { text: ["Step one"], actions: [{ label: "Next", to: 1 }] },
      { text: ["Step two"], actions: [] },
    ];
    expect(readWidgetScreen({ program: program(screens), screen: 0 })).toEqual(
      screens[0]
    );
    expect(readWidgetScreen({ program: program(screens), screen: 1 })).toEqual(
      screens[1]
    );
  });

  it.each([
    "export default () => null",
    WIDGET_PROGRAM_PREFIX + "{",
    program(Array.from({ length: 17 }, () => ({ text: [], actions: [] }))),
    program([{ text: ["a".repeat(256 + 1)], actions: [] }]),
    program([{ text: [], actions: [{ label: "Next", to: 1 }] }]),
    program([{ text: [], actions: [{ label: "Next", to: "other" }] }]),
  ])("rejects legacy and invalid programs", (source) => {
    expect(readWidgetScreen({ program: source, screen: 0 })).toBeNull();
  });

  it("projects recognized data fields only", () => {
    const view = { text: ["Step one"], actions: [{ label: "Next", to: 0 }] };
    const source = program([
      {
        ...view,
        style: "bold",
        actions: [{ ...view.actions[0], note: "extra" }],
      },
    ]);
    expect(readWidgetScreen({ program: source, screen: 0 })).toEqual(view);
  });
});
