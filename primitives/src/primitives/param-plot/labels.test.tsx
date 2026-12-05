import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import en from "../../i18n/en.json";
import { paramPlot } from "./index";
import { boundaryLabels } from "./label-fixtures";
import { paramsSchema } from "./schema";

afterEach(cleanup);
for (const unicode of [false, true])
  it(`retains complete boundary ${unicode ? "Unicode" : "W"} labels outside SVG`, () => {
    const params = boundaryLabels(unicode);
    const Component = paramPlot.component;
    const { container } = render(
      <Component params={paramsSchema.parse(params)} mode="watch" labels={en} />
    );
    expect(container.querySelectorAll("[data-full-curve-id]")).toHaveLength(
      params.curves.length
    );
    params.curves.forEach((curve, i) => {
      expect(
        container.querySelectorAll("[data-full-curve-id]")[i].textContent
      ).toBe(curve.id);
      expect(
        container.querySelectorAll("[data-full-curve-label]")[i].textContent
      ).toBe(curve.label);
    });
    params.points.forEach((point, i) => {
      expect(
        container.querySelectorAll("[data-full-point-label]")[i].textContent
      ).toBe(point.label);
    });
    expect(screen.getByRole("img").textContent).not.toContain(
      params.curves[0].label
    );
  });
