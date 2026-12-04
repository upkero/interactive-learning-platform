import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium, expect, firefox, webkit } from "@playwright/test";

// Run against Next dev with NEXT_PUBLIC_ENABLE_WIDGET_PREVIEW=true and
// the separate #35 host configured for the exact app origin.
const browserName = process.env.WIDGET_PREVIEW_BROWSER ?? "chromium";
const browsers = { chromium, firefox, webkit };
const browserType = browsers[browserName];
assert.ok(browserType, `Unsupported browser: ${browserName}`);
const appOrigin = process.env.WIDGET_PREVIEW_APP_URL;
const widgetOrigin = process.env.WIDGET_PREVIEW_HOST_URL;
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
        title: "Declarative counter",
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
  [`/api/v1/parts/${partId}`]: part,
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

async function openPart(page) {
  await page.route(`${appOrigin}/api/v1/**`, (route) => {
    const path = new URL(route.request().url()).pathname;
    return Object.hasOwn(fixtures, path)
      ? route.fulfill({ json: fixtures[path] })
      : route.fulfill({ status: 404 });
  });
  const response = await page.goto(`${appOrigin}/en/parts/${partId}`, {
    timeout: 60_000,
  });
  assert.equal(response.status(), 200);
  assert.equal(
    response.headers()["content-security-policy"],
    `frame-src ${widgetOrigin}`
  );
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
    const browser = await browserType.launch({
      executablePath:
        browserName === "chromium" ? process.env.CHROMIUM_PATH : undefined,
    });
    t.after(() => browser.close());

    const page = await browser.newPage();
    await openPart(page);
    const iframe = page.locator(frameSelector);
    await expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
    await expect(iframe).toHaveAttribute("referrerpolicy", "no-referrer");
    const frame = page.frameLocator(frameSelector);
    const counter = frame.getByRole("button", { name: "Count: 2" });
    await expect(counter).toHaveAttribute("data-mode", "steps");
    await expect(frame.locator("html")).toHaveAttribute("lang", "en");
    await counter.click();
    await expect(frame.getByRole("button", { name: "Count: 3" })).toBeVisible();
    await page.getByRole("button", { name: "Next screen" }).click();
    await expect(page.getByText("Second screen")).toBeVisible();
    await expect(frame.getByRole("button", { name: "Count: 3" })).toBeVisible();
    const declarative = page.frameLocator('iframe[title="Declarative counter"]');
    await expect(declarative.getByRole("heading")).toHaveText("Count: 0");
    await declarative.getByRole("button", { name: "Set count" }).click();
    await expect(declarative.getByRole("heading")).toHaveText("Count: 2");
    await expect(frame.getByRole("button", { name: "Count: 3" })).toBeVisible();
    await page.close();

    const unavailable = await browser.newPage();
    await unavailable.route(`${widgetOrigin}/host.html`, (route) =>
      route.abort()
    );
    await openPart(unavailable);
    await expect(
      unavailable.getByText("This interactive widget is unavailable.")
    ).toHaveCount(2, { timeout: 12_000 });
    await expect(unavailable.locator(frameSelector)).toHaveCount(0);
  }
);
