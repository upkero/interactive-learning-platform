import { fireEvent, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { graphMessages } from "../graph-messages";
import { treeOps } from "../tree-ops";
import { paramPlot } from "../param-plot";
import { arrayOps } from "../array-ops";
import { laneTimeline } from "../lane-timeline";
import en from "../../i18n/en.json";
import { primitiveRegistry } from "../../registry";
// Simulate the untyped JSON/registry boundary used by the page renderer.
const component = (id: string) =>
  primitiveRegistry.find((v) => v.id === id)!.component;
afterEach(cleanup);
const next = () =>
  fireEvent.click(screen.getByRole("button", { name: "Next" }));

it("asks only when a visible channel condition determines delivery", () => {
  const C = component(graphMessages.id);
  render(
    <C params={graphMessages.examples[1].params} mode="predict" labels={en} />
  );
  next();
  expect(screen.getByRole("img").getAttribute("aria-label")).not.toMatch(
    /outcome|lost|delivered|✓|×/
  );
  expect(screen.getByRole("group")).toHaveAccessibleName(
    "Will the message be delivered over this channel?"
  );
  fireEvent.click(screen.getByRole("button", { name: "No" }));
  expect(screen.getByText("Correct", { exact: true })).toBeInTheDocument();
  next();
  expect(screen.queryByRole("group")).not.toBeInTheDocument();
  next();
  expect(screen.getByRole("img")).toHaveAttribute(
    "aria-label",
    "Sending DATA retry: A → B. The channel is open."
  );
  expect(screen.getByRole("group")).toHaveAccessibleName(
    "Will the message be delivered over this channel?"
  );
  fireEvent.click(screen.getByRole("button", { name: "Yes" }));
  expect(screen.getByText("Correct", { exact: true })).toBeInTheDocument();
});

for (const scenario of [
  { index: 1, action: "rotate-right", node: "key-2", before: "3", after: "2" },
  { index: 2, action: "sift-up", node: "key-1", before: "3", after: "3" },
  { index: 3, action: "split", node: "b-0", before: "1,2,3", after: "2" },
])
  it(`renders a different SVG for each actual ${scenario.action} and restores it on Back`, () => {
    const C = component(treeOps.id);
    render(
      <C
        params={treeOps.examples[scenario.index].params}
        mode="steps"
        labels={en}
      />
    );
    const svg = screen.getByRole("img");
    for (
      let i = 0;
      i < 200 &&
      !(
        svg.getAttribute("data-phase") === "before" &&
        svg.getAttribute("data-action") === scenario.action
      );
      i++
    )
      next();
    expect(svg).toHaveAttribute("data-phase", "before");
    const before = svg.innerHTML;
    expect(svg.querySelector("[data-node-id]")).toHaveAttribute(
      "data-keys",
      scenario.before
    );
    const position = svg
      .querySelector(`[data-node-id="${scenario.node}"]`)!
      .getAttribute("style");
    next();
    expect(svg).toHaveAttribute("data-phase", "after");
    expect(svg.querySelector("[data-node-id]")).toHaveAttribute(
      "data-keys",
      scenario.after
    );
    expect(svg.innerHTML).not.toBe(before);
    expect(
      svg
        .querySelector(`[data-node-id="${scenario.node}"]`)!
        .getAttribute("style")
    ).not.toBe(position);
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(svg.innerHTML).toBe(before);
  });

it("shows the search target during comparisons and after the search completes", () => {
  const C = component(arrayOps.id);
  render(<C params={arrayOps.examples[3].params} mode="steps" labels={en} />);
  for (let i = 0; i < 20; i++) {
    expect(screen.getByText("Target: 7", { exact: true })).toBeInTheDocument();
    if (screen.getByRole("button", { name: "Next" }).hasAttribute("disabled"))
      break;
    next();
  }
  expect(screen.getByRole("img").getAttribute("aria-label")).toContain(
    "Target: 7"
  );
});

it("uses different fill patterns for interval kinds and exposes their legend", () => {
  const C = component(laneTimeline.id);
  render(
    <C params={laneTimeline.examples[3].params} mode="steps" labels={en} />
  );
  const svg = screen.getByRole("img");
  const run = svg.querySelector('[data-kind="run"]')!,
    wait = svg.querySelector('[data-kind="wait"]')!,
    lock = svg.querySelector('[data-kind="lock"]')!;
  expect(wait.getAttribute("style")).not.toBe(run.getAttribute("style"));
  expect(wait.getAttribute("style")).not.toBe(lock.getAttribute("style"));
  expect(wait.getAttribute("class")).not.toBe(run.getAttribute("class"));
  for (const label of ["Running", "Waiting", "Lock held"])
    expect(screen.getByText(label, { exact: true })).toBeInTheDocument();
});

it("checks plot answers at exactly the argument displayed and applies omitted curve defaults", () => {
  const C = component(paramPlot.id);
  render(
    <C
      params={{
        xMin: 1.975,
        xMax: 2.075,
        samples: 10,
        predictQuestions: 10,
        curves: [
          { id: "line", label: "Line", function: "linear", factor: 1.977 },
          { id: "square", label: "Square", function: "quadratic" },
        ],
      }}
      mode="predict"
      labels={en}
    />
  );
  expect(screen.getByRole("img").outerHTML).not.toMatch(/NaN|undefined/);
  expect(screen.getByRole("group")).toHaveAccessibleName(
    "Which curve has the greatest value at x = 1.975?"
  );
  fireEvent.click(screen.getByRole("button", { name: "Value: line" }));
  expect(screen.getByText("Correct", { exact: true })).toBeInTheDocument();
  next();
  expect(screen.getByRole("img")).toHaveAttribute("data-x", "1.99");
  fireEvent.click(screen.getByRole("button", { name: "Value: square" }));
  expect(screen.getByText("Correct", { exact: true })).toBeInTheDocument();
});

it("draws the reply arrow toward the actual TCP receiver", () => {
  const C = component(graphMessages.id);
  render(
    <C params={graphMessages.examples[0].params} mode="steps" labels={en} />
  );
  next();
  next();
  next();
  const edge = screen.getByRole("img").querySelector("[data-message-edge]")!;
  expect(edge).toHaveAttribute("data-from", "S");
  expect(edge).toHaveAttribute("data-to", "C");
  expect(Number(edge.getAttribute("x2"))).toBeLessThan(
    Number(edge.getAttribute("x1"))
  );
  expect(edge.getAttribute("marker-end")).toMatch(/^url\(#.+\)$/);
});
for (const p of [
  { xMin: 2.001, xMax: 2.009, scale: "linear" },
  { xMin: 10, xMax: 10.000000000000002, scale: "log" },
])
  it(`preserves distinct axis positions and values for ${p.scale} narrow domains`, () => {
    const C = component(paramPlot.id);
    render(
      <C
        params={{
          ...p,
          curves: [{ id: "line", label: "n", function: "linear" }],
        }}
        mode="watch"
        labels={en}
      />
    );
    const ticks = Array.from(
      screen.getByRole("img").querySelectorAll('[data-axis="x"]')
    );
    expect(ticks.length).toBeGreaterThanOrEqual(2);
    const labels = ticks.map((tick) => tick.textContent!);
    expect(new Set(labels).size).toBe(ticks.length);
    for (const tick of ticks)
      expect(Number(tick.textContent)).toBe(
        Number(tick.getAttribute("data-value"))
      );
    expect(
      Number(ticks.at(-1)!.getAttribute("x")) -
        Number(ticks[0].getAttribute("x"))
    ).toBeGreaterThan(200);
  });
