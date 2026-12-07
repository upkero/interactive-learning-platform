import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { chromium, expect, firefox, webkit } from "@playwright/test";

// Preview runs against Next dev. Production checks use the standalone build
// and the loopback proxy with an exact-origin frame policy.
const browserName = process.env.WIDGET_PREVIEW_BROWSER ?? "chromium";
const browsers = { chromium, firefox, webkit };
const browserType = browsers[browserName];
assert.ok(browserType, `Unsupported browser: ${browserName}`);
const appOrigin = process.env.WIDGET_PREVIEW_APP_URL;
const widgetOrigin = process.env.WIDGET_PREVIEW_HOST_URL;
const production = process.env.WIDGET_TEST_PRODUCTION === "true";
const declarativeTitle = "Declarative counter";
const declarativeSelector = `iframe[title="${declarativeTitle}"]`;
const unavailableText = "This interactive widget is unavailable.";
const partId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const documentId = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const widgetId = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
const userId = "11111111-1111-4111-8111-111111111111";
const partTitle = "Preview part";
const widgetTitle = "Counter preview";
const frameSelector = `iframe[title="${widgetTitle}"]`;

const part = {
  id: partId,
  document_id: documentId,
  index: 0,
  status: "published",
  title: partTitle,
  content: {
    schema_version: 1,
    title: partTitle,
    markdown:
      '# Code preview\n\n::widget{ref="counter"}\n\n::widget{ref="program"}\n\n::widget{ref="declarative"}',
    widgets: {
      counter: {
        status: "ready",
        kind: "code",
        widget_id: widgetId,
        title: widgetTitle,
        params: { count: 2 },
        labels: { label: "Count" },
        compiled_js: `const { createElement, useState } = globalThis.__GRASP_DEPS__.react;
          export default function Counter({ params, labels, mode }) {
            const [count, setCount] = useState(params.count);
            return createElement('button', { onClick: () => setCount(count + 1), 'data-mode': mode }, labels.label + ': ' + count);
          }`,
      },
      declarative: {
        status: "ready",
        kind: "code",
        widget_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        title: declarativeTitle,
        compiled_js: null,
        format: "grasp-json",
        format_version: 2,
        params: { count: 2 },
        labels: { count: "Count: {n}" },
        widget_program: {
          version: 2,
          variables: { count: 0 },
          frames: [{
            nodes: [
              { kind: "heading", text: { key: "count", fallback: "Count: {n}", values: { n: { state: "count" } } } },
              { kind: "button", label: "Set count", actions: [{
                type: "set", state: "count", value: { param: "count", fallback: 0 },
              }] },
            ],
          }],
        },
      },
      program: {
        status: "ready",
        kind: "code",
        widget_id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
        title: "Program preview",
        compiled_js: `grasp-widget-v1\n${JSON.stringify({
          screens: [
            {
              text: ["First screen"],
              actions: [{ label: "Next screen", to: 1 }],
            },
            { text: ["Second screen"], actions: [] },
          ],
        })}`,
      },
    },
  },
};

const fixtures = {
  "/api/v1/me": {
    id: userId,
    email: "preview@example.test",
    display_name: "Widget Preview",
    locale: "en",
    created_at: "2026-01-01T00:00:00Z",
  },
  "/api/v1/me/quota": {
    available: 5,
    monthly_limit: 5,
    period_start: "2026-01-01",
    period_end: "2026-02-01",
  },
  [`/api/v1/documents/${documentId}`]: {
    id: documentId,
    title: "Preview document",
    parts: [],
    status: "done",
    role: "owner",
    page_count: 1,
    source_url: null,
  },
};

let stageSession;
async function openPart(page) {
  if (production) {
    if (!stageSession) {
      const login = await page.request.post(`${appOrigin}/api/v1/auth/login`, {
        data: { email: "widget-stage@example.com", password: "widget-stage-ci-password" },
      });
      assert.equal(login.status(), 200, await login.text());
      stageSession = (await page.context().cookies(appOrigin)).find(({ name }) => name === "grasp_session");
      assert.ok(stageSession, "the real API must issue a session cookie");
    }
    await page.context().addCookies([stageSession]);
  } else {
    await page.route(`${appOrigin}/api/v1/**`, (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path === `/api/v1/parts/${partId}`) return route.fulfill({ json: part });
      return Object.hasOwn(fixtures, path)
        ? route.fulfill({ json: fixtures[path] })
        : route.fulfill({ status: 404 });
    });
  }
  const response = await page.goto(`${appOrigin}/en/parts/${partId}`, {
    timeout: 60_000,
  });
  assert.equal(response.status(), 200);
  if (production) assert.match(response.headers().server, /^nginx\b/);
  assert.equal(
    response.headers()["content-security-policy"],
    `frame-src ${widgetOrigin}`
  );
}

function collectDiagnostics(t, page) {
  const events = [];
  const hostRequest = (url) => new URL(url).origin === widgetOrigin;
  page.on("console", (message) => {
    const location = message.location().url;
    if (message.type() === "error" || (location !== "" && hostRequest(location))) {
      const detailHandle = message.args()[1];
      if (message.text().startsWith("widget.error") && detailHandle) {
        void detailHandle.jsonValue().then(
          (detail) => events.push(`widget.error ${JSON.stringify(detail)}`),
          () => events.push(message.text())
        );
      } else {
        events.push(`console ${message.text()} at ${location}`);
      }
    }
  });
  page.on("pageerror", (error) => events.push(`pageerror ${error.message}`));
  page.on("response", (response) => {
    if (hostRequest(response.url())) events.push(`HTTP ${response.status()} ${response.url()}`);
  });
  page.on("requestfailed", (request) => {
    if (hostRequest(request.url())) events.push(`requestfailed ${request.url()} ${request.failure()?.errorText}`);
  });
  page.on("worker", (worker) => events.push(`Worker created (${new URL(worker.url()).protocol})`));
  t.after(() => t.diagnostic(events.join("\n")));
}

async function openBrowser(t) {
  const browser = await browserType.launch({
    executablePath: browserName === "chromium" ? process.env.CHROMIUM_PATH : undefined,
  });
  t.after(() => browser.close());
  return browser;
}

test(
  "Э6 renders a ready code widget in the shared preview host and falls back when the host is unavailable",
  {
    skip:
      !appOrigin || !widgetOrigin
        ? "Set WIDGET_PREVIEW_APP_URL and WIDGET_PREVIEW_HOST_URL"
        : false,
    timeout: 90_000,
  },
  async (t) => {
    const browser = await openBrowser(t);
    const page = await browser.newPage({ ignoreHTTPSErrors: production });
    collectDiagnostics(t, page);
    await openPart(page);
    const iframe = page.locator(frameSelector);
    const frame = page.frameLocator(frameSelector);
    if (production) {
      await expect(iframe).toHaveCount(0);
      await expect(page.getByRole("note", { name: widgetTitle })).toContainText(unavailableText);
      const hostResponse = await page.request.get(`${widgetOrigin}/host.html`);
      assert.equal(hostResponse.status(), 200);
      assert.match(hostResponse.headers()["content-security-policy"], /(?:^|; )connect-src 'none';/);
      assert.ok(hostResponse.headers()["content-security-policy"].includes(`frame-ancestors ${appOrigin};`));
    } else {
      await expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
      await expect(iframe).toHaveAttribute("referrerpolicy", "no-referrer");
      const counter = frame.getByRole("button", { name: "Count: 2" });
      await expect(counter).toHaveAttribute("data-mode", "steps");
      await expect(frame.locator("html")).toHaveAttribute("lang", "en");
      await counter.click();
      await expect(frame.getByRole("button", { name: "Count: 3" })).toBeVisible();
      await page.getByRole("button", { name: "Next screen" }).click();
      await expect(page.getByText("Second screen")).toBeVisible();
    }
    await expect(page.locator(declarativeSelector)).toHaveAttribute("sandbox", "allow-scripts");
    const declarative = page.frameLocator(declarativeSelector);
    await expect(declarative.getByRole("heading")).toHaveText("Count: 0");
    await declarative.getByRole("button", { name: "Set count" }).click();
    await expect(declarative.getByRole("heading")).toHaveText("Count: 2");
    if (!production) await expect(frame.getByRole("button", { name: "Count: 3" })).toBeVisible();
    await page.close();

    const unavailable = await browser.newPage({ ignoreHTTPSErrors: production });
    await unavailable.route(`${widgetOrigin}/host.html`, (route) =>
      route.abort()
    );
    await openPart(unavailable);
    await expect(
      unavailable.getByRole("note", { name: declarativeTitle }).getByText(unavailableText)
    ).toBeVisible({ timeout: 12_000 });
    await expect(unavailable.locator(frameSelector)).toHaveCount(0);
  }
);

test("Э6 sends the system theme to the allowed iframe and updates it in place", {
  skip: !appOrigin || !widgetOrigin,
  timeout: 90_000,
}, async (t) => {
  const browser = await openBrowser(t);
  const page = await browser.newPage({
    colorScheme: "dark",
    ignoreHTTPSErrors: production,
    viewport: { width: 1280, height: 900 },
  });
  collectDiagnostics(t, page);
  await openPart(page);

  const widget = page.frameLocator(declarativeSelector);
  await expect(widget.locator("html")).toHaveAttribute("data-theme", "dark");
  await widget.getByRole("button", { name: "Set count" }).click();
  await expect(widget.getByRole("heading")).toHaveText("Count: 2");
  await page.getByRole("button", { name: "Theme", exact: true }).click();
  const preferences = page.getByRole("dialog", { name: "Theme" });
  await preferences.getByRole("radio", { name: "Light" }).check();
  await expect(widget.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(widget.getByRole("heading")).toHaveText("Count: 2");
});

for (const stage of ["init", "dispatch"]) {
  test(`production Э6 shows the fallback within five seconds for a busy Worker during ${stage}`, {
    skip: !production || !appOrigin || !widgetOrigin,
    timeout: 45_000,
  }, async (t) => {
    const browser = await openBrowser(t);
    const page = await browser.newPage({ ignoreHTTPSErrors: true, viewport: { width: 1280, height: 1400 } });
    collectDiagnostics(t, page);
    let workerStarted;
    let workerBusy;
    let workerFinished;
    let workerTerminated;
    await page.exposeBinding("reportWorkerDeadline", (_source, event, time) => {
      if (event === "start") workerStarted = time;
      if (event === "busy") workerBusy = time;
      if (event === "finished") workerFinished = time;
      if (event === "terminate") workerTerminated = time;
    });
    await page.addInitScript(({ origin, stage }) => {
      if (new URL(location.href).origin !== origin) return;
      const NativeWorker = globalThis.Worker;
      const NativeBlob = globalThis.Blob;
      // This test-only handler runs on the real worker thread before the normal
      // request handler. The workload is bounded even when termination fails.
      const busyHandler = `self.addEventListener("message", ({ data }) => {
        if (!data.stageDeadlineTest) return;
        self.postMessage({ stageDeadlineEvent: "busy" });
        const until = performance.now() + 5500;
        while (performance.now() < until) {
          for (let i = 0; i < 2048; i++) Math.imul(i, 17);
        }
        self.postMessage({ stageDeadlineEvent: "finished" });
      });\n`;
      globalThis.Blob = class extends NativeBlob {
        constructor(parts, options) {
          super(options?.type === "text/javascript" ? [busyHandler, ...parts] : parts, options);
        }
      };
      const timestamp = () => performance.timeOrigin + performance.now();
      let clickStarted;
      document.addEventListener("click", () => { clickStarted = timestamp(); }, { capture: true });
      globalThis.Worker = class extends NativeWorker {
        selected = false;
        constructor(url, options) {
          super(url, options);
          this.addEventListener("message", ({ data }) => {
            if (data.stageDeadlineEvent) void globalThis.reportWorkerDeadline(data.stageDeadlineEvent, timestamp());
          });
        }
        postMessage(message, ...options) {
          if (message.type === "init") this.selected = message.inputs.params.deadlineTest === true;
          if (this.selected && message.type === stage) {
            void globalThis.reportWorkerDeadline("start", stage === "dispatch" ? clickStarted : timestamp());
            super.postMessage({ ...message, stageDeadlineTest: true }, ...options);
          } else {
            super.postMessage(message, ...options);
          }
        }
        terminate() {
          super.terminate();
          if (this.selected) void globalThis.reportWorkerDeadline("terminate", timestamp());
        }
      };
    }, { origin: widgetOrigin, stage });

    await page.addInitScript(({ title, fallback }) => {
      if (window !== window.top) return;
      const measure = () => {
        const note = Array.from(document.querySelectorAll('[role="note"]'))
          .find((element) => element.getAttribute("aria-label") === title && element.textContent.includes(fallback));
        const bounds = note?.getBoundingClientRect();
        if (bounds?.width && bounds.height && bounds.top < window.innerHeight && bounds.bottom > 0
            && getComputedStyle(note).visibility === "visible") {
          globalThis.fallbackVisibleAt = performance.timeOrigin + performance.now();
        } else {
          requestAnimationFrame(measure);
        }
      };
      requestAnimationFrame(measure);
    }, { title: declarativeTitle, fallback: unavailableText });

    await openPart(page);
    const neighbor = page.frameLocator('iframe[title="Neighbor"]');
    const neighborButton = neighbor.getByRole("button", { name: "Set count" });
    if (stage === "dispatch") {
      const stalledButton = page.frameLocator(declarativeSelector).getByRole("button", { name: "Set count" });
      await stalledButton.click();
    }
    await expect.poll(() => workerStarted).toBeGreaterThan(0);
    await expect.poll(() => workerBusy).toBeGreaterThan(0);
    const pageRespondedAt = await page.evaluate(() => new Promise((resolve) => {
      requestAnimationFrame(() => resolve(performance.timeOrigin + performance.now()));
    }));
    await neighborButton.click();
    const neighborRespondedAt = await neighbor.getByRole("heading", { name: "Count: 2" })
      .evaluate(() => performance.timeOrigin + performance.now());
    const fallbackVisibleAt = await page.waitForFunction(() => globalThis.fallbackVisibleAt, undefined, { timeout: 6000 })
      .then((handle) => handle.jsonValue());
    await expect.poll(() => workerTerminated).toBeGreaterThan(0);
    assert.ok(pageRespondedAt < workerTerminated, "the material page must render while the worker is busy");
    assert.ok(workerBusy < neighborRespondedAt, "the worker must be processing before the neighbor replies");
    assert.ok(neighborRespondedAt < workerTerminated, "neighbor must respond during the workload");
    assert.equal(workerFinished, undefined, "the worker must be stopped before completing the workload");
    assert.ok(workerTerminated <= fallbackVisibleAt, "worker must terminate before the fallback is shown");
    const elapsed = fallbackVisibleAt - workerStarted;
    assert.ok(elapsed > 0 && elapsed <= 5000, `fallback appeared after ${elapsed.toFixed(1)} ms`);
    t.diagnostic(`Visible fallback for ${stage}: ${elapsed.toFixed(1)} ms`);
    await expect(page.locator(declarativeSelector)).toHaveCount(0);
    await expect(neighborButton).toBeEnabled();
  });
}

test("the built material page rejects a widget redirect to another origin", {
  skip: !production || !appOrigin || !widgetOrigin,
}, async (t) => {
  const browser = await openBrowser(t);
  const page = await browser.newPage({ ignoreHTTPSErrors: true });
  const deniedDestination = `${appOrigin}/en/login`;
  const responses = [];
  page.on("response", (response) => {
    if (response.url() === deniedDestination) responses.push(response.status());
  });
  const headers = { "x-grasp-stage-redirect": "1" };
  const redirect = await page.request.get(`${widgetOrigin}/host.html`, { headers, maxRedirects: 0 });
  assert.equal(redirect.status(), 302);
  assert.equal(redirect.headers().location, deniedDestination);
  await page.setExtraHTTPHeaders(headers);
  await openPart(page);
  await expect(page.getByRole("note", { name: declarativeTitle }).getByText(unavailableText))
    .toBeVisible({ timeout: 12_000 });
  await expect(page.locator(declarativeSelector)).toHaveCount(0);
  assert.deepEqual(responses, [], "the disallowed origin must not receive the frame navigation");
});

test("the published material matches the isolated /run reference", {
  skip: !production || browserName !== "chromium",
}, async (t) => {
  const reference = JSON.parse(await readFile(process.env.WIDGET_STAGE_REFERENCE, "utf8"));
  const browser = await openBrowser(t);
  const page = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 1280, height: 1400 },
  });
  await openPart(page);
  const response = await page.request.get(`${appOrigin}/api/v1/parts/${partId}`);
  assert.equal(response.status(), 200);
  const material = await response.json();
  assert.equal(material.status, "published");
  const actual = material.content.widgets.declarative;
  for (const key of ["widget_id", "widget_program", "labels", "params", "format", "format_version"]) {
    assert.deepEqual(actual[key], reference.widget[key], key);
  }
  assert.equal(actual.mode, reference.mode);

  for (const [asset, digest] of Object.entries(reference.manifest)) {
    const resource = await page.request.get(`${widgetOrigin}/${asset}`);
    assert.equal(resource.status(), 200);
    assert.equal(createHash("sha256").update(await resource.body()).digest("hex"), digest, asset);
  }

  const frame = page.frameLocator(declarativeSelector);
  await expect(frame.locator("html")).toHaveAttribute("lang", reference.locale);
  await expect(frame.locator("html")).toHaveAttribute("data-theme", reference.theme);
  const scene = frame.getByRole("img", { name: "Reference scene" });
  await scene.scrollIntoViewIfNeeded();
  const local = await scene.evaluate((svg) => {
    const rect = svg.getBoundingClientRect();
    return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
  });
  assert.deepEqual(local, { x: 0, y: 0, width: 96, height: 32 });
  const image = await page.screenshot({ clip: await scene.boundingBox(), animations: "disabled" });

  // Compare only the widget's fixed-size vector scene, excluding the page layout
  // and native controls whose rasterization can vary across Linux images.
  const decoder = await browser.newPage();
  const equal = await decoder.evaluate(async ({ expected, actual, crop }) => {
    async function pixels(base64, x, y) {
      const image = new Image();
      image.src = `data:image/png;base64,${base64}`;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = crop.width;
      canvas.height = crop.height;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(image, x, y, crop.width, crop.height, 0, 0, crop.width, crop.height);
      return ctx.getImageData(0, 0, crop.width, crop.height).data;
    }
    const a = await pixels(expected, crop.x, crop.y);
    const b = await pixels(actual, 0, 0);
    return a.every((value, index) => value === b[index]);
  }, { expected: reference.png, actual: image.toString("base64"), crop: local });
  assert.ok(equal, "the rendered scene must match the actual /run PNG pixel for pixel");
  t.diagnostic("Matched 96 × 32 scene pixels and all immutable host assets");
});
