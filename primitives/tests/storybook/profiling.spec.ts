import { test, expect } from "@playwright/test";
interface Devtools {
  ready(): boolean;
  start(): void;
  stop(): void;
  complete(): boolean;
  export(): {
    version: number;
    dataForRoots: {
      commitData: { duration: number; effectDuration: number | null }[];
    }[];
  };
}
declare global {
  interface Window {
    graspDevtools: Devtools;
    renderMeasurements: { phase: string; actualDurationMs: number }[];
  }
}
for (const id of ["array-ops", "graph-messages"])
  test(`${id}: React render actualDuration across every maximum-size transition with DevTools export`, async ({
    page,
  }) => {
    test.setTimeout(90000);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 1000, height: 1100 });
    await page.addInitScript(() => {
      window.renderMeasurements = [];
      window.addEventListener("grasp:react-render", (event) =>
        window.renderMeasurements.push((event as CustomEvent).detail)
      );
    });
    await page.goto(`/profile/profiling.html?primitive=${id}`);
    const app = page.frameLocator("iframe");
    await expect(app.getByRole("img")).toHaveCount(1);
    await expect
      .poll(() => page.evaluate(() => window.graspDevtools.ready()))
      .toBe(true);
    const mountMeasurements = await page.evaluate(() =>
      window.renderMeasurements.filter((row) => row.phase === "mount")
    );
    expect(mountMeasurements.length).toBeGreaterThan(0);
    await page.evaluate(() => {
      window.renderMeasurements = [];
      window.graspDevtools.start();
    });
    const next = app.getByRole("button", { name: "Next", exact: true });
    const frames: { step: string; svgElements: number }[] = [];
    for (let i = 0; i < 200; i++) {
      frames.push({
        step: await app.getByText(/^Step \d+ of \d+$/).innerText(),
        svgElements: await app.locator("svg *").count(),
      });
      if (await next.isDisabled()) break;
      await next.click();
    }
    await expect(app.getByText(/^Step (\d+) of \1$/)).toBeVisible();
    await page.evaluate(() => window.graspDevtools.stop());
    await expect
      .poll(() => page.evaluate(() => window.graspDevtools.complete()))
      .toBe(true);
    const profile = await page.evaluate(() => window.graspDevtools.export());
    const measurements = await page.evaluate(() =>
      window.renderMeasurements.filter((row) => row.phase !== "mount")
    );
    expect(profile.version).toBe(5);
    expect(
      profile.dataForRoots.flatMap((root) => root.commitData).length
    ).toBeGreaterThanOrEqual(frames.length - 1);
    expect(measurements.length).toBeGreaterThanOrEqual(frames.length - 1);
    expect(
      Math.max(...measurements.map((row) => row.actualDurationMs))
    ).toBeLessThan(16);
    await test.info().attach(`${id}-react-devtools-profile.json`, {
      body: JSON.stringify(profile),
      contentType: "application/json",
    });
    await test.info().attach(`${id}-react-render-actualDuration.json`, {
      body: JSON.stringify({
        metric: "React Profiler actualDuration (render subtree), milliseconds",
        commitPhaseDurationMeasured: false,
        id,
        viewport: 800,
        frames,
        mountMeasurements,
        measurements,
      }),
      contentType: "application/json",
    });
  });
