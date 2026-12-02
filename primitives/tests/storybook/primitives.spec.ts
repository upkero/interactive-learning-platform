import { readFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
interface Entry {
  id: string;
  modes: string[];
  examples: { name: string; mode: string }[];
}
const entries: Entry[] = JSON.parse(
  readFileSync("dist/catalog.json", "utf8")
).primitives;

async function checkFrame(page: Page) {
  await expect(page.getByRole("img")).toHaveAccessibleName(/\S/);
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(
    await page.getByRole("img").evaluate((el) => el.outerHTML)
  ).not.toMatch(/NaN|Infinity|undefined/);
  await page.evaluate(() => document.fonts.ready);
  const clipped = await page
    .getByRole("img")
    .locator("text")
    .evaluateAll((nodes) =>
      nodes.flatMap((node) => {
        const box = node.getBoundingClientRect();
        return box.left < -1 || box.right > window.innerWidth + 1
          ? [node.textContent]
          : [];
      })
    );
  expect(clipped, "SVG labels must stay inside the viewport").toEqual([]);
}

async function capture(page: Page, parts: string[], name: string) {
  await checkFrame(page);
  const dir = join(
    process.cwd(),
    "test-results",
    "screenshots",
    "primitives",
    ...parts
  );
  mkdirSync(dir, { recursive: true });
  const path = join(dir, `${name}.png`);
  await page.locator(".primitive-preview").screenshot({
    path,
    animations: "disabled",
    caret: "hide",
  });
  await test.info().attach([...parts, name].join("/"), {
    path,
    contentType: "image/png",
  });
}

for (const entry of entries)
  for (const example of entry.examples)
    for (const mode of entry.modes) {
      test(`${entry.id}/${example.name}/${mode}: locales, themes and widths`, async ({
        page,
      }) => {
        test.setTimeout(90000);
        await page.emulateMedia({ reducedMotion: "reduce" });
        const errors: string[] = [];
        page.on("pageerror", (e) => errors.push(e.message));
        for (const locale of ["ru", "en"])
          for (const theme of ["light", "dark"])
            for (const width of [320, 800]) {
              await page.setViewportSize({ width, height: 900 });
              await page.goto(
                `/iframe.html?id=primitives-${entry.id}--${example.name}&viewMode=story&args=mode:${mode}&globals=locale:${locale};theme:${theme}`
              );
              await expect(page.getByRole("img")).toHaveCount(1);
              await expect(page.getByRole("img")).toHaveAccessibleName(/\S/);
              await expect(page.getByRole("alert")).toHaveCount(0);
              await expect(page.locator(".primitive-preview")).toHaveAttribute(
                "data-theme",
                theme
              );
              expect(
                await page.evaluate(
                  () =>
                    document.documentElement.scrollWidth <= window.innerWidth
                )
              ).toBe(true);
              const parts = [entry.id, example.name, mode];
              const variant = `${locale}-${theme}-${width}`;
              await capture(page, parts, variant);
              {
                const next = page.getByRole("button", {
                  name: locale === "ru" ? "Далее" : "Next",
                  exact: true,
                });
                let capturedQuestion = false;
                // Visit every intermediate frame in every supported mode.
                for (let i = 0; i < 200; i++) {
                  await checkFrame(page);
                  if (
                    mode === "predict" &&
                    (await page.locator("fieldset").count())
                  ) {
                    await expect(next).toBeDisabled();
                    if (!capturedQuestion) {
                      await capture(page, parts, `${variant}-question`);
                      capturedQuestion = true;
                    }
                    await page.locator("fieldset button").first().focus();
                    await page.keyboard.press("Enter");
                    await expect(next).toBeEnabled();
                  }
                  if (await next.isDisabled()) break;
                  await next.click();
                }
                await expect(
                  page.getByText(
                    locale === "ru" ? /^Шаг (\d+) из \1$/ : /^Step (\d+) of \1$/
                  )
                ).toBeVisible();
                await capture(page, parts, `${variant}-final`);
              }
            }
        expect(errors).toEqual([]);
      });
    }
for (const id of ["array-ops", "graph-messages"])
  test(`${id}: maximum-size update profiling`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 800, height: 900 });
    await page.addInitScript(() => {
      const state = window as unknown as { durations: number[] };
      state.durations = [];
      window.addEventListener("grasp:profile", (event) => {
        const detail = (
          event as CustomEvent<{ phase: string; duration: number }>
        ).detail;
        if (detail.phase !== "mount") state.durations.push(detail.duration);
      });
    });
    await page.goto(`/iframe.html?id=primitives-${id}--maximum&viewMode=story`);
    const next = page.getByRole("button", { name: "Next", exact: true });
    for (let i = 0; i < 10; i++) await next.click();
    const durations = await page.evaluate(
      () => (window as unknown as { durations: number[] }).durations
    );
    expect(durations.length).toBeGreaterThan(0);
    await test.info().attach("react-update-durations.json", {
      body: JSON.stringify({ id, viewport: 800, durations }),
      contentType: "application/json",
    });
    expect(Math.max(...durations)).toBeLessThan(16);
  });

test("active automaton edges remain unfilled curves", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(
    "/iframe.html?id=primitives-state-machine--process-states&viewMode=story&args=mode:steps"
  );
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByRole("img").locator("path").first()).toHaveCSS(
    "fill",
    "none"
  );
});
