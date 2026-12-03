import { test, expect, type Page } from "@playwright/test";
import { boundaryLabels } from "../../src/primitives/graph-messages/label-fixtures";

async function checkText(page: Page) {
  const elements = page.locator(
    "[data-full-node-id], [data-full-node-name], [data-message-label], svg [data-node-badge]"
  );
  const boxes = await elements.evaluateAll((nodes) =>
    nodes.map((node) => {
      const range = document.createRange();
      range.selectNodeContents(node);
      const measured =
        node.namespaceURI === "http://www.w3.org/2000/svg"
          ? [node.getBoundingClientRect()]
          : Array.from(range.getClientRects());
      const rects = measured.map((rect) => ({
        left: rect.left,
        right: rect.right,
        top: rect.top,
        bottom: rect.bottom,
      }));
      return { text: node.textContent, rects };
    })
  );
  const width = await page.evaluate(() => window.innerWidth);
  for (const box of boxes) {
    expect(box.rects.length, `No visible text: ${box.text}`).toBeGreaterThan(0);
    for (const rect of box.rects) {
      expect(rect.left, box.text!).toBeGreaterThanOrEqual(-0.5);
      expect(rect.right, box.text!).toBeLessThanOrEqual(width + 0.5);
    }
  }
  for (let i = 0; i < boxes.length; i++)
    for (let j = i + 1; j < boxes.length; j++) {
      const overlap = boxes[i].rects.some((a) =>
        boxes[j].rects.some(
          (b) =>
            Math.min(a.right, b.right) > Math.max(a.left, b.left) + 0.5 &&
            Math.min(a.bottom, b.bottom) > Math.max(a.top, b.top) + 0.5
        )
      );
      expect(
        overlap,
        `Overlapping text: ${boxes[i].text} / ${boxes[j].text}`
      ).toBe(false);
    }
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    )
  ).toBe(true);
}
for (const width of [320, 800])
  for (const scenario of [
    { story: "long-labels-two-nodes", count: 2 as const, unicode: false },
    { story: "long-labels-eight-nodes", count: 8 as const, unicode: false },
    { story: "long-unicode-labels", count: 8 as const, unicode: true },
  ])
    test(`${scenario.story}: full 32-character labels wrap at ${width}px`, async ({
      page,
    }) => {
      test.setTimeout(120000);
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width, height: 900 });
      const params = boundaryLabels(scenario.count, scenario.unicode);
      const errors: string[] = [];
      page.on("pageerror", (error) => errors.push(error.message));
      for (const locale of ["en", "ru"])
        for (const theme of ["light", "dark"]) {
          await page.goto(
            `/iframe.html?id=primitives-graph-messages--${scenario.story}&viewMode=story&args=mode:steps&globals=locale:${locale};theme:${theme}`
          );
          await expect(page.getByRole("img")).toHaveCount(1);
          await expect(page.locator("[data-node-details]")).toHaveCount(
            scenario.count
          );
          for (let i = 0; i < scenario.count; i++) {
            expect(
              await page.locator("[data-full-node-id]").nth(i).textContent()
            ).toBe(params.nodes[i].id);
            expect(
              await page.locator("[data-full-node-name]").nth(i).textContent()
            ).toBe(params.nodes[i].label);
          }
          expect(
            await page
              .locator("[data-full-node-name]")
              .first()
              .evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
          ).toBeGreaterThanOrEqual(14);
          const next = page.getByRole("button", {
            name: locale === "ru" ? "Далее" : "Next",
            exact: true,
          });
          for (let frame = 0; frame < 41; frame++) {
            await checkText(page);
            if (frame === 1) {
              expect(
                await page.locator("[data-message-label]").textContent()
              ).toBe(params.messages[0].label);
              await test
                .info()
                .attach(`${scenario.story}-${width}-${locale}-${theme}.png`, {
                  body: await page
                    .locator(".primitive-preview")
                    .screenshot({ animations: "disabled" }),
                  contentType: "image/png",
                });
            }
            if (frame < 40) {
              await expect(next).toBeEnabled();
              await next.click();
            }
          }
          await expect(next).toBeDisabled();
          await page
            .getByRole("button", {
              name: locale === "ru" ? "Назад" : "Back",
              exact: true,
            })
            .click();
          await checkText(page);
        }
      expect(errors).toEqual([]);
    });
