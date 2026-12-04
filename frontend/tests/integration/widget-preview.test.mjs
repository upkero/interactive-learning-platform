import assert from "node:assert/strict";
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

async function openPart(page, material = part) {
  await page.route(`${appOrigin}/api/v1/**`, (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === `/api/v1/parts/${partId}`) return route.fulfill({ json: material });
    return Object.hasOwn(fixtures, path)
      ? route.fulfill({ json: fixtures[path] })
      : route.fulfill({ status: 404 });
  });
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

for (const stage of ["init", "dispatch"]) {
  test(`production Э6 shows the fallback within five seconds for a stalled ${stage}`, {
    skip: !production || !appOrigin || !widgetOrigin,
    timeout: 45_000,
  }, async (t) => {
    const browser = await openBrowser(t);
    const page = await browser.newPage({ ignoreHTTPSErrors: true, viewport: { width: 1200, height: 900 } });
    collectDiagnostics(t, page);
    let workerStarted;
    let workerTerminated;
    await page.exposeBinding("reportWorkerDeadline", (_source, event, time) => {
      if (event === "start") workerStarted = time;
      if (event === "terminate") workerTerminated = time;
    });
    await page.addInitScript(({ origin, stage }) => {
      if (new URL(location.href).origin !== origin) return;
      const NativeWorker = globalThis.Worker;
      const timestamp = () => performance.timeOrigin + performance.now();
      let clickStarted;
      document.addEventListener("click", () => { clickStarted = timestamp(); }, { capture: true });
      globalThis.Worker = class extends NativeWorker {
        selected = false;
        postMessage(message, ...options) {
          if (message.type === "init") this.selected = message.inputs.params.deadlineTest === true;
          if (this.selected && message.type === stage) {
            void globalThis.reportWorkerDeadline("start", stage === "dispatch" ? clickStarted : timestamp());
            return;
          }
          super.postMessage(message, ...options);
        }
        terminate() {
          super.terminate();
          if (this.selected) void globalThis.reportWorkerDeadline("terminate", timestamp());
        }
      };
    }, { origin: widgetOrigin, stage });

    const material = structuredClone(part);
    material.content.markdown = '::widget{ref="declarative"}\n\n::widget{ref="neighbor"}';
    const stalled = material.content.widgets.declarative;
    material.content.widgets.neighbor = {
      ...structuredClone(stalled),
      widget_id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
      title: "Neighbor",
    };
    stalled.params.deadlineTest = true;

    await page.addInitScript(({ title, fallback }) => {
      if (window !== window.top) return;
      const measure = () => {
        const note = Array.from(document.querySelectorAll('[role="note"]'))
          .find((element) => element.getAttribute("aria-label") === title && element.textContent.includes(fallback));
        if (note?.getClientRects().length && getComputedStyle(note).visibility === "visible") {
          globalThis.fallbackVisibleAt = performance.timeOrigin + performance.now();
        } else {
          requestAnimationFrame(measure);
        }
      };
      requestAnimationFrame(measure);
    }, { title: declarativeTitle, fallback: unavailableText });

    await openPart(page, material);
    const neighbor = page.frameLocator('iframe[title="Neighbor"]');
    const neighborButton = neighbor.getByRole("button", { name: "Set count" });
    if (stage === "dispatch") {
      const stalledButton = page.frameLocator(declarativeSelector).getByRole("button", { name: "Set count" });
      await stalledButton.click();
    }
    await expect.poll(() => workerStarted).toBeGreaterThan(0);
    await neighborButton.click();
    const neighborRespondedAt = await neighbor.getByRole("heading", { name: "Count: 2" })
      .evaluate(() => performance.timeOrigin + performance.now());
    const fallbackVisibleAt = await page.waitForFunction(() => globalThis.fallbackVisibleAt, undefined, { timeout: 6000 })
      .then((handle) => handle.jsonValue());
    await expect.poll(() => workerTerminated).toBeGreaterThan(0);
    assert.ok(neighborRespondedAt < fallbackVisibleAt, "neighbor must respond during the stall");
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
