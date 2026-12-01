import { readFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
interface Entry {
  id: string;
  modes: string[];
  examples: { name: string; mode: string }[];
}
const entries: Entry[] = JSON.parse(
  readFileSync("dist/catalog.json", "utf8")
).primitives;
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
              if (mode === "predict") {
                const next = page.getByRole("button", {
                  name: locale === "ru" ? "Далее" : "Next",
                  exact: true,
                });
                // Traverse to the first prediction (or completion for a single-curve demo).
                for (let i = 0; i < 200; i++) {
                  if (await page.locator("fieldset").count()) {
                    await expect(next).toBeDisabled();
                    await page.locator("fieldset button").first().focus();
                    await page.keyboard.press("Enter");
                    await expect(next).toBeEnabled();
                    await next.click();
                    break;
                  }
                  if (await next.isDisabled()) break;
                  await next.click();
                }
              }
            }
        expect(errors).toEqual([]);
      });
    }
for (const entry of entries)
  for (const theme of ["light", "dark"]) {
    test(`${entry.id}: capture ${theme}`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width: 800, height: 900 });
      await page.goto(
        `/iframe.html?id=primitives-${entry.id}--${entry.examples[0].name}&viewMode=story&globals=locale:ru;theme:${theme}`
      );
      await expect(page.getByRole("img")).toBeVisible();
      const dir = join(process.cwd(), "test-results", "screenshots");
      mkdirSync(dir, { recursive: true });
      await page.screenshot({
        path: join(dir, `${entry.id}-${theme}.png`),
        fullPage: true,
      });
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
