import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const host = "http://127.0.0.1:4173/host.html";
const evil = readFileSync(new URL("./fixtures/evil/probe.js", import.meta.url), "utf8");
const good = `const React = globalThis.__GRASP_DEPS__.react;
export default function Widget({params, onEvent}) {
  React.useEffect(() => { onEvent(params); }, []);
  return React.createElement('div', {id: 'widget', style: {height: '125px', color: 'var(--g-color-text)'}}, 'Hello widget');
}`;

async function openFrame(page: Page, connect = true) {
  await page.goto("/");
  await page.evaluate(async (src) => {
    Object.assign(window, { messages: [] });
    const frame = document.createElement("iframe");
    frame.setAttribute("sandbox", "allow-scripts");
    frame.src = src;
    frame.style.width = "600px";
    const loaded = new Promise<void>((resolve) => frame.addEventListener("load", () => resolve(), { once: true }));
    document.body.append(frame);
    await loaded;
  }, host);
  await page.frameLocator("iframe").locator("#root").waitFor({ state: "attached" });
  if (connect) await connectFrame(page);
}

async function connectFrame(page: Page) {
  await page.evaluate(async () => {
    const channel = new MessageChannel();
    const state = window as unknown as { messages: unknown[]; port: MessagePort };
    state.port = channel.port1;
    const connected = new Promise<void>((resolve) => {
      channel.port1.onmessage = (event) => {
        state.messages.push(event.data);
        if (event.data?.type === "grasp:connected") resolve();
      };
    });
    document.querySelector("iframe")?.contentWindow?.postMessage({ type: "grasp:connect" }, "*", [channel.port2]);
    await connected;
  });
}

async function init(page: Page, code: string, theme = "light") {
  await page.evaluate(({ code, theme }) => {
    (window as unknown as { port: MessagePort }).port.postMessage({
      type: "grasp:init", code, params: { value: 42 }, mode: "watch", labels: {}, theme, locale: "en",
    });
  }, { code, theme });
}

async function messages(page: Page) {
  return page.evaluate(() => (window as unknown as { messages: Array<Record<string, unknown>> }).messages);
}

test("host serves CSP and assets with CORS", async ({ request }) => {
  const response = await request.get(host);
  expect(response.ok()).toBeTruthy();
  const csp = response.headers()["content-security-policy"];
  expect(csp).toContain("default-src 'none'");
  expect(csp).toContain("connect-src 'none'");
  expect(csp).toContain("img-src data: blob:");
  expect(csp).toContain("frame-ancestors http://127.0.0.1:4174");
  expect(csp).toContain("form-action 'none'");
  const html = await response.text();
  const asset = html.match(/(?:src|href)="(\.\/assets\/[^\"]+)"/);
  expect(asset).not.toBeNull();
  const assetResponse = await request.get(new URL(asset![1], host).href);
  expect(assetResponse.headers()["access-control-allow-origin"]).toBe("*");
});

test("untrusted code cannot access the parent, storage, network, popup or form", async ({ page }) => {
  await openFrame(page);
  await init(page, evil);
  await expect.poll(async () => (await messages(page)).find((message) => message.type === "grasp:state"), { timeout: 10_000 }).toBeTruthy();
  const state = (await messages(page)).find((message) => message.type === "grasp:state")?.state;
  expect(state).toMatchObject({ cookie: "SecurityError", storage: "SecurityError", parent: "SecurityError", image: "blocked", fetch: "blocked" });
  expect([true, "InvalidAccessError"]).toContain((state as { popup: unknown }).popup);
  expect(await page.evaluate(async () => (await fetch("/attempts")).json())).toEqual([]);
});

test("render, state, resize and theme update use the same frame", async ({ page }) => {
  await openFrame(page);
  await init(page, good);
  await expect(page.frameLocator("iframe").locator("#widget")).toHaveText("Hello widget");
  await expect.poll(async () => (await messages(page)).some((message) => message.type === "grasp:ready")).toBe(true);
  await expect.poll(async () => (await messages(page)).some((message) => message.type === "grasp:resize" && message.height === 125)).toBe(true);
  await page.locator("iframe").evaluate((frame) => { frame.style.height = "125px"; });
  const dimensions = await page.frameLocator("iframe").locator("html").evaluate((html) => ({
    viewport: html.clientHeight, content: html.scrollHeight,
  }));
  expect(dimensions).toEqual({ viewport: 125, content: 125 });
  await expect.poll(async () => (await messages(page)).some((message) => message.type === "grasp:state" && JSON.stringify(message.state) === '{"value":42}')).toBe(true);
  const widget = page.frameLocator("iframe").locator("#widget");
  const lightColor = await widget.evaluate((element) => {
    element.dataset.identity = "original";
    return getComputedStyle(element).color;
  });
  const frame = page.frames().find((frame) => frame.url().startsWith(host));
  await page.evaluate(() => {
    (window as unknown as { port: MessagePort }).port.postMessage({ type: "grasp:theme", theme: "dark" });
  });
  await expect(page.frameLocator("iframe").locator("html")).toHaveAttribute("data-theme", "dark");
  expect(page.frames().find((item) => item.url().startsWith(host))).toBe(frame);
  await expect(widget).toHaveAttribute("data-identity", "original");
  await expect.poll(() => widget.evaluate((element) => getComputedStyle(element).color)).not.toBe(lightColor);
});

test("render errors are reported and foreign messages are ignored", async ({ page }) => {
  await openFrame(page, false);
  await page.evaluate(() => {
    const rogue = document.createElement("iframe");
    rogue.id = "rogue";
    document.body.append(rogue);
  });
  const rogue = await page.locator("#rogue").contentFrame();
  await rogue.locator("body").evaluate(() => {
    const channel = new MessageChannel();
    channel.port1.onmessage = () => { document.body.dataset.connected = "yes"; };
    window.parent.frames[0].postMessage({ type: "grasp:connect" }, "*", [channel.port2]);
  });
  await connectFrame(page);
  await init(page, "export default function Broken() { throw new Error('render failure'); }");
  await expect.poll(async () => (await messages(page)).some((message) => message.type === "grasp:error" && String(message.message).includes("render failure"))).toBe(true);
  await expect(rogue.locator("body")).not.toHaveAttribute("data-connected", "yes");
});

test("top-level harness renders the same widget and reports ready", async ({ page }) => {
  await page.setViewportSize({ width: 600, height: 400 });
  await openFrame(page);
  await init(page, good);
  const iframeWidget = page.frameLocator("iframe").locator("#widget");
  await expect(iframeWidget).toHaveText("Hello widget");
  const iframeScreenshot = await iframeWidget.screenshot({ animations: "disabled" });
  await page.goto(host);
  await page.waitForFunction(() => "__graspHarness" in window);
  await page.evaluate((code) => {
    const harness = (window as unknown as { __graspHarness: { init: (message: unknown) => void } }).__graspHarness;
    harness.init({ type: "grasp:init", code, params: { value: 42 }, mode: "watch", labels: {}, theme: "light", locale: "en" });
  }, good);
  await expect(page.locator("#widget")).toHaveText("Hello widget");
  const harnessScreenshot = await page.locator("#widget").screenshot({ animations: "disabled" });
  expect(harnessScreenshot.equals(iframeScreenshot)).toBe(true);
  await expect.poll(() => page.evaluate(() => (window as unknown as { __graspHarness: { outbox: Array<{ type: string }> } }).__graspHarness.outbox.some((message) => message.type === "grasp:ready"))).toBe(true);
});

test("the standalone harness loads the host artifact under the sandbox prefix", async ({ page }) => {
  const assets = new Set<string>();
  page.on("response", (response) => {
    const path = new URL(response.url()).pathname;
    if (response.ok() && path.startsWith("/host/assets/")) assets.add(path);
  });
  const response = await page.goto("/host/host.html");
  expect(response?.ok()).toBe(true);
  await page.waitForFunction(() => "__graspHarness" in window);
  await page.evaluate((code) => {
    const harness = (window as unknown as { __graspHarness: { init: (message: unknown) => void } }).__graspHarness;
    harness.init({ type: "grasp:init", code, params: {}, mode: "watch", labels: {}, theme: "light", locale: "en" });
  }, good);
  await expect(page.locator("#widget")).toHaveText("Hello widget");
  expect([...assets]).toContain("/host/assets/config.js");
  expect([...assets].some((path) => path.endsWith(".css"))).toBe(true);
  expect([...assets].some((path) => path.endsWith(".js") && path !== "/host/assets/config.js")).toBe(true);
});

test("empty content reports its initial height after a delayed connection", async ({ page }) => {
  await openFrame(page, false);
  // Allow the initial ResizeObserver delivery to occur before connecting the port.
  await page.waitForTimeout(250);
  await connectFrame(page);
  await init(page, "export default function Empty() { return null; }");
  await expect.poll(async () => (await messages(page)).some((message) => message.type === "grasp:ready")).toBe(true);
  await expect.poll(async () => (await messages(page)).some((message) => message.type === "grasp:resize" && message.height === 0)).toBe(true);
});


test("updates sent while the module imports reach the initial render", async ({ page }) => {
  await openFrame(page);
  await init(page, `await new Promise(resolve => setTimeout(resolve, 500));
    const React = globalThis.__GRASP_DEPS__.react;
    export default function Widget({params, labels, mode}) {
      return React.createElement('span', { id: 'late' }, params.value + ':' + labels.text + ':' + mode);
    }`);
  await page.evaluate(() => (window as unknown as { port: MessagePort }).port.postMessage({
    type: 'grasp:update', params: { value: 'latest' }, mode: 'steps', labels: { text: 'updated' }, locale: 'ru',
  }));
  await expect(page.frameLocator('iframe').locator('#late')).toHaveText('latest:updated:steps');
  await expect(page.frameLocator('iframe').locator('html')).toHaveAttribute('lang', 'ru');
});

test("declarative program renders and handles state through the iframe channel", async ({ page }) => {
  await page.addInitScript(() => {
    let workerScript: string;
    let answered = false;
    const NativeWorker = globalThis.Worker;
    const revokeScript = URL.revokeObjectURL.bind(URL);
    globalThis.Worker = class extends NativeWorker {
      constructor(url: string | URL, options?: WorkerOptions) {
        super(url, options);
        workerScript = String(url);
        this.addEventListener("message", () => { answered = true; }, { once: true });
      }
    };
    URL.revokeObjectURL = (url) => {
      if (url === workerScript) {
        document.documentElement.dataset.workerScriptRelease = answered ? "after-response" : "early";
      }
      revokeScript(url);
    };
  });
  await openFrame(page);
  const message = {
    type: "grasp:init",
    program: JSON.stringify({
      version: 2,
      variables: { count: 0 },
      frames: [{ nodes: [
        { kind: "heading", text: { key: "count", fallback: "Count {n}", values: { n: { state: "count" } } } },
        { kind: "button", label: "Increment", actions: [
          { type: "add", state: "count", value: 1 },
          { type: "emit", name: "count", value: { state: "count" } },
        ] },
      ] }],
    }),
    params: {}, mode: "steps", labels: {}, theme: "light", locale: "en",
  };
  await page.evaluate((message) => {
    (window as unknown as { port: MessagePort }).port.postMessage(message);
  }, message);
  const frame = page.frameLocator("iframe");
  await expect(frame.getByRole("heading")).toHaveText("Count 0");
  await expect(frame.locator("html")).toHaveAttribute("data-worker-script-release", "after-response");
  await expect.poll(async () => (await messages(page)).some((message) => message.type === "grasp:ready")).toBe(true);
  const describeView = (root: HTMLElement) => {
    const origin = root.getBoundingClientRect();
    return [...root.querySelectorAll("h2, button")].map((element) => {
      const { x, y, width, height } = element.getBoundingClientRect();
      const { color, font } = getComputedStyle(element);
      return { x: x - origin.x, y: y - origin.y, width, height, color, font, text: element.textContent };
    });
  };
  const frameView = await frame.locator("#root").evaluate(describeView);
  const harnessPage = await page.context().newPage();
  await harnessPage.setViewportSize({ width: 600, height: 500 });
  await harnessPage.goto("/host/host.html");
  await harnessPage.waitForFunction(() => "__graspHarness" in window);
  await harnessPage.evaluate((message) => {
    const { __graspHarness } = window as unknown as { __graspHarness: { init: (message: unknown) => void } };
    void __graspHarness.init(message);
  }, message);
  await expect(harnessPage.getByRole("heading")).toHaveText("Count 0");
  expect(await harnessPage.locator("#root").evaluate(describeView)).toEqual(frameView);
  await harnessPage.close();
  await frame.getByRole("button", { name: "Increment" }).click();
  await expect(frame.getByRole("heading")).toHaveText("Count 1");
  await expect.poll(async () => (await messages(page)).find((message) => message.type === "grasp:state"))
    .toMatchObject({ state: { name: "count", value: 1 } });
  const lightBackground = await frame.locator(".program-column")
    .evaluate((element) => getComputedStyle(element).backgroundColor);
  await page.evaluate(() => {
    const { port } = window as unknown as { port: MessagePort };
    port.postMessage({ type: "grasp:theme", theme: "dark" });
    port.postMessage({ type: "grasp:update", params: {}, mode: "steps", labels: { count: "Счёт {n}" }, locale: "ru" });
  });
  await expect(frame.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(frame.locator("html")).toHaveAttribute("lang", "ru");
  await expect(frame.getByRole("heading")).toHaveText("Счёт 1");
  await expect.poll(() => frame.locator(".program-column")
    .evaluate((element) => getComputedStyle(element).backgroundColor)).not.toBe(lightBackground);
});

for (const stage of ["init", "dispatch"] as const) {
  test(`declarative worker deadline during ${stage} leaves a neighboring widget responsive`, async ({ page }, testInfo) => {
    await page.addInitScript(({ host, stage }) => {
      if (location.href !== `${host}#stalled`) return;
      const NativeWorker = window.Worker;
      window.Worker = class extends NativeWorker {
        override postMessage(message: { type: string }, options?: StructuredSerializeOptions): void {
          if (message.type !== stage) super.postMessage(message, options);
        }
        override terminate(): void {
          document.documentElement.dataset.workerTerminated = "true";
          super.terminate();
        }
      };
    }, { host, stage });
    await page.goto("/");
    await page.evaluate(async ({ host, stage }) => {
      const program = JSON.stringify({
        version: 2,
        variables: { count: 0 },
        frames: [{ nodes: [
          { kind: "heading", text: { key: "count", fallback: "Count {n}", values: { n: { state: "count" } } } },
          { kind: "button", label: "Increment", actions: [{ type: "add", state: "count", value: 1 }] },
        ] }],
      });
      const entry = async (id: string) => {
        const iframe = document.createElement("iframe");
        iframe.id = id;
        iframe.sandbox.add("allow-scripts");
        iframe.src = `${host}#${id}`;
        await new Promise<void>((resolve) => {
          iframe.onload = () => resolve();
          document.body.append(iframe);
        });
        const channel = new MessageChannel();
        channel.port1.onmessage = ({ data }) => {
          if (data.type === "grasp:connected") {
            if (id === "stalled" && stage === "init") iframe.dataset.started = String(performance.now());
            channel.port1.postMessage({
              type: "grasp:init", program, params: {}, mode: "steps", labels: {}, theme: "light", locale: "en",
            });
          }
          if (data.type === "grasp:error" && iframe.dataset.started) {
            iframe.dataset.elapsed = String(performance.now() - Number(iframe.dataset.started));
            iframe.dataset.error = data.message;
          }
        };
        iframe.contentWindow?.postMessage({ type: "grasp:connect" }, "*", [channel.port2]);
      };
      await Promise.all([entry("stalled"), entry("neighbor")]);
    }, { host, stage });
    const stalled = page.locator("#stalled");
    if (stage === "dispatch") {
      await page.frameLocator("#stalled").getByRole("button", { name: "Increment" }).click();
      await stalled.evaluate((frame) => { frame.dataset.started = String(performance.now()); });
    }
    const neighbor = page.frameLocator("#neighbor");
    await neighbor.getByRole("button", { name: "Increment" }).click();
    await expect(neighbor.getByRole("heading")).toHaveText("Count 1");
    await expect(stalled).toHaveAttribute("data-error", "Widget execution timeout", { timeout: 5_000 });
    const elapsed = Number(await stalled.getAttribute("data-elapsed"));
    expect(elapsed).toBeGreaterThan(0);
    expect(elapsed).toBeLessThanOrEqual(5_000);
    testInfo.annotations.push({ type: "worker-deadline-ms", description: elapsed.toFixed(1) });
    await expect(page.frameLocator("#stalled").locator("html")).toHaveAttribute("data-worker-terminated", "true");
    await neighbor.getByRole("button", { name: "Increment" }).click();
    await expect(neighbor.getByRole("heading")).toHaveText("Count 2");
  });
}

test("rapid repeated clicks do not activate a control in the next frame", async ({ page }) => {
  await openFrame(page);
  await page.evaluate(() => {
    const { port } = window as unknown as { port: MessagePort };
    const program = {
      version: 2,
      frames: [
        { nodes: [{ kind: "button", label: "Advance", actions: [{ type: "goto", frame: 1 }] }] },
        { nodes: [
          { kind: "button", label: "Confirm", actions: [{ type: "emit", name: "confirmed", value: true }] },
          { kind: "button", label: "Ping", actions: [{ type: "emit", name: "ping", value: true }] },
        ] },
      ],
    };
    port.postMessage({
      type: "grasp:init", program: JSON.stringify(program), params: {}, mode: "steps",
      labels: {}, theme: "light", locale: "en",
    });
  });
  const frame = page.frameLocator("iframe");
  await frame.getByRole("button", { name: "Advance" }).evaluate((button: HTMLButtonElement) => {
    button.click();
    button.click();
  });

  // A later event confirms that the earlier action reached the worker first.
  await frame.getByRole("button", { name: "Ping" }).click();
  const events = async () => (await messages(page)).filter((message) => message.type === "grasp:state");
  const ping = { type: "grasp:state", state: { name: "ping", value: true } };
  await expect.poll(events).toContainEqual(ping);
  expect(await events()).toEqual([ping]);

  await frame.getByRole("button", { name: "Confirm" }).click();
  await expect.poll(events).toEqual([ping, { type: "grasp:state", state: { name: "confirmed", value: true } }]);
});

test("rapid repeated Next clicks advance only once from the same frame", async ({ page }) => {
  await openFrame(page);
  await page.evaluate(() => {
    const { port } = window as unknown as { port: MessagePort };
    const program = {
      version: 2,
      frames: [
        { nodes: [{ kind: "heading", text: "First frame" }] },
        { nodes: [
          { kind: "heading", text: "Second frame" },
          { kind: "button", label: "Confirm frame", actions: [{ type: "emit", name: "second-frame", value: true }] },
        ] },
        { nodes: [{ kind: "heading", text: "Third frame" }] },
      ],
    };
    port.postMessage({
      type: "grasp:init", program: JSON.stringify(program), params: {}, mode: "steps",
      labels: {}, theme: "light", locale: "en",
    });
  });
  const frame = page.frameLocator("iframe");
  const next = frame.getByRole("button", { name: "Next" });
  await expect(frame.getByRole("heading")).toHaveText("First frame");
  await next.evaluate((button: HTMLButtonElement) => {
    button.click();
    button.click();
  });

  // Confirm the frame from the worker after both queued clicks have been processed.
  await frame.getByRole("button", { name: "Confirm frame" }).click();
  await expect.poll(() => messages(page)).toContainEqual({
    type: "grasp:state", state: { name: "second-frame", value: true },
  });
  await expect(frame.getByRole("heading")).toHaveText("Second frame");

  await next.click();
  await expect(frame.getByRole("heading")).toHaveText("Third frame");
});
