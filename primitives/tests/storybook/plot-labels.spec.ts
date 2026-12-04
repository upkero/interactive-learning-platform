import { test, expect, type Page } from "@playwright/test";
import { boundaryLabels } from "../../src/primitives/param-plot/label-fixtures";

async function checkText(page: Page) {
  const issues = await page
    .locator(
      "[data-full-curve-id], [data-full-curve-label], [data-full-point-label], svg[role=img] text"
    )
    .evaluateAll((nodes) => {
      const scene = document
        .querySelector(".primitive-preview")!
        .getBoundingClientRect();
      const issues: string[] = [];
      const boxes = nodes.map((node) => {
        const range = document.createRange();
        range.selectNodeContents(node);
        const rects =
          node.namespaceURI === "http://www.w3.org/2000/svg"
            ? [node.getBoundingClientRect()]
            : Array.from(range.getClientRects());
        if (!rects.length) issues.push(`Invisible: ${node.textContent}`);
        for (const rect of rects) {
          if (
            rect.left < Math.max(scene.left, 0) - 0.5 ||
            rect.right > Math.min(scene.right, window.innerWidth) + 0.5 ||
            rect.top < scene.top - 0.5 ||
            rect.bottom > scene.bottom + 0.5
          )
            issues.push(`Clipped: ${node.textContent}`);
        }
        return { text: node.textContent, rects };
      });
      for (let i = 0; i < boxes.length; i++)
        for (let j = i + 1; j < boxes.length; j++)
          if (
            boxes[i].rects.some((a) =>
              boxes[j].rects.some(
                (b) =>
                  Math.min(a.right, b.right) > Math.max(a.left, b.left) + 0.5 &&
                  Math.min(a.bottom, b.bottom) > Math.max(a.top, b.top) + 0.5
              )
            )
          )
            issues.push(`Overlap: ${boxes[i].text} / ${boxes[j].text}`);
      return issues;
    });
  expect(
    issues,
    "Full labels must fit their container and remain disjoint"
  ).toEqual([]);
}

for (const width of [320, 800]) {
  for (const { story, markers, coordinates } of [
    {
      story: "coincident-points",
      markers: ["1"],
      coordinates: ["Alpha, Beta (x = 10)"],
    },
    {
      story: "nearby-points",
      markers: ["1"],
      coordinates: ["Alpha (x = 10), Beta (x = 10.001)"],
    },
    {
      story: "overlapping-point-labels",
      markers: ["1", "2"],
      coordinates: ["Alpha (x = 10)", "Beta (x = 11.3)"],
    },
  ]) {
    test(`param-plot: ${story} remain readable at ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto(
        `/iframe.html?id=primitives-param-plot--${story}&viewMode=story`
      );
      await page.evaluate(() => document.fonts.ready);
      await expect(page.locator("[data-point-guide]")).toHaveCount(
        markers.length
      );
      await expect(page.locator("[data-point-marker]")).toHaveText(markers);
      await expect(page.locator("[data-full-point-label]")).toHaveText([
        "Alpha",
        "Beta",
      ]);
      await expect(
        page
          .locator("li")
          .filter({ has: page.locator("[data-full-point-label]") })
      ).toHaveText(coordinates);
      await checkText(page);
    });
  }
}

for (const width of [320, 800])
  for (const unicode of [false, true])
    test(`param-plot: full boundary ${unicode ? "Unicode" : "W"} labels at ${width}px`, async ({
      page,
    }) => {
      test.setTimeout(90000);
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width, height: 1000 });
      const params = boundaryLabels(unicode);
      const errors: string[] = [];
      page.on("pageerror", (error) => errors.push(error.message));
      for (const locale of ["ru", "en"])
        for (const theme of ["light", "dark"]) {
          const story = unicode ? "long-unicode-labels" : "long-labels";
          await page.goto(
            `/iframe.html?id=primitives-param-plot--${story}&viewMode=story&globals=locale:${locale};theme:${theme}`
          );
          await expect(page.locator("[data-curve-details]")).toHaveCount(
            params.curves.length
          );
          await page.evaluate(() => document.fonts.ready);
          for (let i = 0; i < params.curves.length; i++) {
            expect(
              await page.locator("[data-full-curve-id]").nth(i).textContent()
            ).toBe(params.curves[i].id);
            expect(
              await page.locator("[data-full-curve-label]").nth(i).textContent()
            ).toBe(params.curves[i].label);
          }
          for (let i = 0; i < params.points.length; i++)
            expect(
              await page.locator("[data-full-point-label]").nth(i).textContent()
            ).toBe(params.points[i].label);
          expect(
            await page
              .locator("[data-full-curve-label]")
              .first()
              .evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
          ).toBeGreaterThanOrEqual(14);
          const next = page.getByRole("button", {
            name: locale === "ru" ? "Далее" : "Next",
            exact: true,
          });
          for (let frame = 0; frame <= params.samples; frame++) {
            await checkText(page);
            if (frame < params.samples) await next.click();
          }
          await expect(next).toBeDisabled();
          await test.info().attach(`${story}-${locale}-${theme}-${width}.png`, {
            body: await page.locator(".primitive-preview").screenshot(),
            contentType: "image/png",
          });
          await page
            .getByRole("button", {
              name: locale === "ru" ? "Назад" : "Back",
              exact: true,
            })
            .click();
          await checkText(page);
          expect(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= window.innerWidth
            )
          ).toBe(true);
        }
      expect(errors).toEqual([]);
    });
