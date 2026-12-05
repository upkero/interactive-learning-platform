import { arch, platform, release, version } from "node:os";
import { test, expect } from "@playwright/test";
interface Devtools {
  commits(): {
    startTime: number;
    endTime: number;
    durationMs: number;
    nativeIntervals: {
      startTime: number;
      endTime: number;
      durationMs: number;
    }[];
  }[];
  resetCommits(): void;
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
    renderMeasurements: {
      phase: string;
      actualDurationMs: number;
      reactVersion: string;
    }[];
  }
}
const scenarios = [
  {
    id: "array-ops",
    scenario: "bubble-sort",
    elements: 12,
    selector: "svg rect",
  },
  {
    id: "array-ops",
    scenario: "binary-search",
    elements: 16,
    selector: "svg rect",
  },
  {
    id: "graph-messages",
    scenario: "dense-graph",
    elements: 28,
    selector: "svg > line",
  },
];

for (const run of [1, 2, 3])
  for (const { id, scenario, elements, selector } of scenarios)
    test(`${scenario} run ${run}: React commit and render across every maximum-size transition`, async ({
      browser,
      page,
    }, info) => {
      test.setTimeout(90000);
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width: 1000, height: 1100 });
      await page.addInitScript(() => {
        window.renderMeasurements = [];
        window.addEventListener("grasp:react-render", (event) =>
          window.renderMeasurements.push((event as CustomEvent).detail)
        );
      });
      await page.goto(
        `/profile/profiling.html?primitive=${id}&scenario=${scenario}`
      );
      expect(await page.evaluate(() => window.crossOriginIsolated)).toBe(true);
      const app = page.frameLocator("iframe");
      await expect(app.getByRole("img")).toHaveCount(1);
      await expect(app.locator(selector)).toHaveCount(elements);
      await expect
        .poll(() => page.evaluate(() => window.graspDevtools.ready()))
        .toBe(true);
      const mountMeasurements = await page.evaluate(() =>
        window.renderMeasurements.filter((row) => row.phase === "mount")
      );
      expect(mountMeasurements.length).toBeGreaterThan(0);
      await expect
        .poll(() => page.evaluate(() => window.graspDevtools.commits().length))
        .toBeGreaterThan(0);
      const mountCommitMeasurements = await page.evaluate(() =>
        window.graspDevtools.commits()
      );
      await page.evaluate(() => {
        window.renderMeasurements = [];
        window.graspDevtools.resetCommits();
        window.graspDevtools.start();
      });
      const next = app.getByRole("button", { name: "Next", exact: true });
      const frames: { step: string; svgElements: number }[] = [];
      const transitions: {
        number: number;
        from: string;
        to: string;
        commits: ReturnType<Devtools["commits"]>;
      }[] = [];
      for (let i = 0; i < 200; i++) {
        frames.push({
          step: await app.getByText(/^Step \d+ of \d+$/).innerText(),
          svgElements: await app.locator("svg *").count(),
        });
        if (await next.isDisabled()) break;
        const before = await page.evaluate(
          () => window.graspDevtools.commits().length
        );
        await next.click();
        await expect
          .poll(() =>
            page.evaluate(() => window.graspDevtools.commits().length)
          )
          .toBeGreaterThan(before);
        transitions.push({
          number: i + 1,
          from: frames[frames.length - 1].step,
          to: await app.getByText(/^Step \d+ of \d+$/).innerText(),
          commits: await page.evaluate(
            (offset) => window.graspDevtools.commits().slice(offset),
            before
          ),
        });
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
      const commitMeasurements = await page.evaluate(() =>
        window.graspDevtools.commits()
      );
      const environment = {
        build: "React production profiling",
        browser: browser.browserType().name(),
        browserVersion: browser.version(),
        userAgent: await page.evaluate(() => navigator.userAgent),
        runner: process.env.RUNNER_ENVIRONMENT ?? "local",
        runnerImage: process.env.ImageOS,
        platform: platform(),
        release: release(),
        osVersion: version(),
        architecture: arch(),
        nodeVersion: process.version,
        workers: info.config.workers,
      };
      await test
        .info()
        .attach(`${scenario}-run-${run}-react-devtools-profile.json`, {
          body: JSON.stringify(profile),
          contentType: "application/json",
        });
      await test
        .info()
        .attach(`${scenario}-run-${run}-react-render-actualDuration.json`, {
          body: JSON.stringify({
            metric:
              "React Profiler actualDuration (render subtree), milliseconds",
            commitPhaseDurationMeasured: true,
            id,
            scenario,
            run,
            environment,
            viewport: 800,
            frames,
            mountMeasurements,
            measurements,
          }),
          contentType: "application/json",
        });
      await test
        .info()
        .attach(`${scenario}-run-${run}-react-commit-phase.json`, {
          body: JSON.stringify({
            metric:
              "React commit upper bound: Profiler.commitTime to onCommitFiberRoot before DevTools processing, milliseconds",
            source:
              "React commit start and root commit callback; includes DOM mutations, layout effects and post-layout bookkeeping. Native Performance Track intervals are retained separately; React omits zero-quantized intervals.",
            crossOriginIsolated: await page.evaluate(
              () => window.crossOriginIsolated
            ),
            documentation:
              "https://react.dev/reference/dev-tools/react-performance-tracks",
            reactVersion: mountMeasurements[0].reactVersion,
            commitPhaseDurationMeasured: true,
            thresholdMs: 16,
            id,
            scenario,
            run,
            environment,
            frames,
            transitions,
            mountCommitMeasurements,
            commitMeasurements,
          }),
          contentType: "application/json",
        });
      expect(transitions).toHaveLength(frames.length - 1);
      expect(commitMeasurements.length).toBeGreaterThanOrEqual(
        frames.length - 1
      );
      expect(
        commitMeasurements.some((row) => row.nativeIntervals.length > 0)
      ).toBe(true);
      for (const transition of transitions) {
        expect(transition.commits.length).toBeGreaterThan(0);
        for (const commit of transition.commits) {
          expect(commit.endTime).toBeGreaterThanOrEqual(commit.startTime);
          expect
            .soft(
              commit.durationMs,
              `transition ${transition.number}: commit bound`
            )
            .toBeLessThan(16);
          for (const native of commit.nativeIntervals) {
            expect(native.endTime).toBeGreaterThan(native.startTime);
            expect
              .soft(
                native.durationMs,
                `transition ${transition.number}: native commit`
              )
              .toBeLessThan(16);
          }
        }
      }
      expect(profile.version).toBe(5);
      expect(
        profile.dataForRoots.flatMap((root) => root.commitData).length
      ).toBeGreaterThanOrEqual(frames.length - 1);
      expect(measurements.length).toBeGreaterThanOrEqual(frames.length - 1);
      expect(
        Math.max(...measurements.map((row) => row.actualDurationMs))
      ).toBeLessThan(16);
    });

test("React commit timing includes layout work independently of render actualDuration", async ({
  page,
}) => {
  await page.goto(
    "/profile/profiling.html?primitive=graph-messages&commitProbe=1"
  );
  await expect(page.frameLocator("iframe").getByRole("img")).toHaveCount(1);
  await expect
    .poll(() => page.evaluate(() => window.graspDevtools.commits().length))
    .toBeGreaterThan(0);
  const commits = await page.evaluate(() => window.graspDevtools.commits());
  expect(commits.some((row) => row.durationMs >= 24)).toBe(true);
});
