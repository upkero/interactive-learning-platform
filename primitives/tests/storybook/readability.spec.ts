import { test, expect, type Locator } from "@playwright/test";
async function disjointLabels(labels: Locator) {
  const boxes = await labels.evaluateAll((elements) =>
    elements.map((element) => {
      const rect = element.getBoundingClientRect();
      return {
        text: element.textContent,
        left: rect.left,
        right: rect.right,
        top: rect.top,
        bottom: rect.bottom,
      };
    })
  );
  for (let i = 0; i < boxes.length; i++)
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i],
        b = boxes[j];
      const overlap =
        Math.min(a.right, b.right) > Math.max(a.left, b.left) + 0.5 &&
        Math.min(a.bottom, b.bottom) > Math.max(a.top, b.top) + 0.5;
      expect(overlap, `Overlapping labels: ${a.text} / ${b.text}`).toBe(false);
    }
}
for (const width of [320, 800]) {
  for (const story of ["tcp-handshake", "three-routers"])
    test(`${story}: directed message and readable labels at ${width}px`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width, height: 900 });
      await page.goto(
        `/iframe.html?id=primitives-graph-messages--${story}&viewMode=story&args=mode:steps`
      );
      const next = page.getByRole("button", { name: "Next", exact: true });
      for (let i = 0; i < (story === "tcp-handshake" ? 3 : 1); i++)
        await next.click();
      const svg = page.getByRole("img");
      const edge = svg.locator("[data-message-edge]");
      await expect(edge).toHaveAttribute("marker-end", /url\(#.+\)/);
      if (story === "tcp-handshake") {
        await expect(edge).toHaveAttribute("data-from", "S");
        await expect(edge).toHaveAttribute("data-to", "C");
        expect(Number(await edge.getAttribute("x2"))).toBeLessThan(
          Number(await edge.getAttribute("x1"))
        );
        await expect(svg.locator("[data-message-label]")).toHaveText("SYN-ACK");
      }
      await disjointLabels(
        svg.locator("[data-node-label], [data-message-label]")
      );
      await expect(svg).toHaveScreenshot(`${story}-${width}.png`, {
        animations: "disabled",
        maxDiffPixelRatio: 0.005,
      });
    });
  for (const domain of [
    { story: "crossover-precision", min: 1.975, max: 2.075 },
    { story: "narrow-domain", min: 2.001, max: 2.009 },
    { story: "adjacent-log-endpoints", min: 10, max: 10.000000000000002 },
  ])
    test(`${domain.story}: accurate distinct axis labels at ${width}px`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width, height: 900 });
      await page.goto(
        `/iframe.html?id=primitives-param-plot--${domain.story}&viewMode=story`
      );
      const svg = page.getByRole("img");
      const ticks = svg.locator('text[data-axis="x"]');
      await expect(ticks.first()).toBeVisible();
      const labels = await ticks.allTextContents();
      expect(labels.length).toBeGreaterThanOrEqual(2);
      expect(new Set(labels).size).toBe(labels.length);
      const positions: number[] = [];
      for (let i = 0; i < labels.length; i++) {
        const value = Number(await ticks.nth(i).getAttribute("data-value"));
        expect(Number(labels[i])).toBe(value);
        expect(value).toBeGreaterThanOrEqual(domain.min);
        expect(value).toBeLessThanOrEqual(domain.max);
        positions.push(Number(await ticks.nth(i).getAttribute("x")));
      }
      expect(positions.at(-1)! - positions[0]).toBeGreaterThan(200);
      await disjointLabels(ticks);
      const outside = await ticks.evaluateAll((elements) =>
        elements
          .filter((element) => {
            const box = element.getBoundingClientRect();
            return box.left < 0 || box.right > window.innerWidth;
          })
          .map((element) => element.textContent)
      );
      expect(outside, "Axis labels must remain inside the viewport").toEqual(
        []
      );
      await expect(svg).toHaveScreenshot(`${domain.story}-${width}.png`, {
        animations: "disabled",
        maxDiffPixelRatio: 0.005,
      });
    });
}
