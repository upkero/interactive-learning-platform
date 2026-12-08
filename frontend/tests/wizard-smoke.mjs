import assert from "node:assert/strict";
import { fork, spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { chromium, expect } from "@playwright/test";

const documentId = "11111111-1111-4111-8111-111111111111";
const otherDocument = "22222222-2222-4222-8222-222222222222";
const firstPart = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const secondPart = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const stepUrl = (step, id = documentId) => `/en/documents/${id}/${step}`;
const script = fileURLToPath(import.meta.url);
const cwd = fileURLToPath(new URL("..", import.meta.url));
const require = createRequire(import.meta.url);

function startFixture(port, events) {
  const connections = new Set();
  const server = createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    if (url.pathname === "/prototype/") {
      void readFile(
        new URL("../../docs/ux/prototype/index.html", import.meta.url)
      ).then(
        (html) =>
          response
            .writeHead(200, { "Content-Type": "text/html; charset=utf-8" })
            .end(html),
        () => response.writeHead(500).end()
      );
      return;
    }
    if (url.pathname !== `/api/v1/documents/${documentId}/events`) {
      response.writeHead(404).end();
      return;
    }
    const cursor = url.searchParams.get("last_event_id");
    process.send({ cursor });
    response.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
    });
    response.flushHeaders();
    connections.add(response);
    response.on("close", () => connections.delete(response));
    for (const event of events.slice(
      events.findIndex(({ id }) => id === cursor) + 1
    )) {
      writeEvent(response, event);
    }
  });
  const heartbeat = setInterval(() => {
    for (const response of connections) response.write(": heartbeat\n\n");
  }, 15_000);
  process.on("message", (event) => {
    events.push(event);
    for (const response of connections) writeEvent(response, event);
  });
  process.once("SIGTERM", () => {
    clearInterval(heartbeat);
    for (const response of connections) response.end();
    server.close(() => process.exit(0));
  });
  server.listen(port, "127.0.0.1", () => {
    process.send({ port: server.address().port });
  });
}

function writeEvent(response, { id, event, ...data }) {
  const payload = JSON.stringify({
    type: event,
    ts: new Date().toISOString(),
    ...data,
  });
  response.write(`id: ${id}\nevent: ${event}\ndata: ${payload}\n\n`);
}

const firstEvent = {
  id: "1:1-0",
  event: "stage",
  stage: "resolving",
  message: "Stage before interruption",
};
const secondEvent = {
  id: "1:2-0",
  event: "stage",
  stage: "assembling",
  message: "Stage after interruption",
};
const answers = { level: "novice", depth: "standard", goal: "exam" };
let fixture;

async function spawnFixture(port = 0, events = []) {
  const child = fork(script, [
    "--fixture",
    String(port),
    JSON.stringify(events),
  ]);
  fixture = child;
  fixture.requests = [];
  child.on("message", (message) => {
    if ("cursor" in message) child.requests.push(message.cursor);
  });
  const [ready] = await once(child, "message");
  return ready.port;
}

async function stopFixture(signal = "SIGKILL") {
  if (!fixture || fixture.exitCode !== null || fixture.signalCode !== null)
    return;
  const exited = once(fixture, "exit");
  fixture.kill(signal);
  await exited;
}

async function availablePort() {
  const probe = createServer().listen(0, "127.0.0.1");
  await once(probe, "listening");
  const { port } = probe.address();
  await new Promise((resolve) => probe.close(resolve));
  return port;
}

async function mockApi(page, options = {}) {
  const state = {
    quota: 1,
    statuses: {},
    parts: [],
    me: {
      id: "owner",
      email: "owner@example.test",
      display_name: "Owner",
      notify_email: false,
      last_answers: answers,
    },
    documentCalls: 0,
    planCalls: [],
    quotaCalls: 0,
    ...options,
  };
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/v1", "");
    if (path.endsWith("/events")) {
      await route.fallback();
    } else if (path === "/me") {
      if (request.method() === "PATCH")
        Object.assign(state.me, request.postDataJSON());
      await route.fulfill({ json: state.me });
    } else if (path === "/me/materials") {
      const filter = new URL(request.url()).searchParams.get("filter");
      await route.fulfill({
        json:
          filter === "shared"
            ? []
            : [
                {
                  document_id: state.materialId ?? otherDocument,
                  title: "Another material",
                  source_type: "md",
                  status: state.statuses[state.materialId ?? otherDocument] ?? "parsed",
                  role: "owner",
                  parts_total: 0,
                  parts_published: 0,
                  parts_failed: 0,
                  updated_at: "2026-12-03T12:00:00Z",
                },
              ],
      });
    } else if (path === "/me/quota") {
      state.quotaCalls++;
      await route.fulfill({
        json: {
          available: state.quota,
          monthly_limit: 3,
          period_start: "2026-12-01",
          period_end: "2027-01-01",
        },
      });
    } else if (path.endsWith("/topics")) {
      await route.fulfill({
        json: {
          topics: [
            { id: "a", title: "Topic A", tokens: 100, level: 1, children: [] },
          ],
        },
      });
    } else if (path.endsWith("/plan")) {
      state.planCalls.push(request.postDataJSON());
      await state.planDelay;
      await route.fulfill({
        json: {
          cost: 1,
          available: state.quota,
          parts: [{ index: 0, title: "Planned part", tokens: 100 }],
        },
      });
    } else if (path.endsWith("/generate")) {
      const id = path.split("/")[2];
      if (state.rejectQuota) {
        state.quota = 0;
        await route.fulfill({
          status: 402,
          json: { error_code: "quota_exceeded", available: 0 },
        });
      } else {
        state.me.last_answers = request.postDataJSON().answers;
        state.statuses[id] = "generating";
        await route.fulfill({
          status: 202,
          json: { document_id: id, part_ids: [firstPart] },
        });
      }
    } else if (/^\/documents\/[^/]+$/.test(path)) {
      const id = path.split("/")[2];
      state.documentCalls++;
      await state.documentDelay;
      await route.fulfill({
        json: {
          id,
          title: "Document",
          role: "owner",
          status: state.statuses[id] ?? "parsed",
          error_code: state.errorCode ?? null,
          parts: state.parts,
          latest_generation: state.latestGeneration,
        },
      });
    } else {
      await route.fulfill({
        status: 404,
        json: { error_code: "document_not_found" },
      });
    }
  });
  return state;
}

async function withPage(browser, test) {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  try {
    await test(page);
    assert.deepEqual(errors, []);
  } finally {
    await page.close();
  }
}

async function run() {
  let upstreamPort = await spawnFixture();
  const port = await availablePort();
  const base = `http://127.0.0.1:${port}`;
  const start = spawn(
    process.execPath,
    [
      require.resolve("next/dist/bin/next"),
      "start",
      "-H",
      "127.0.0.1",
      "-p",
      String(port),
    ],
    {
      cwd,
      env: {
        ...process.env,
        API_INTERNAL_URL: `http://127.0.0.1:${upstreamPort}`,
      },
      stdio: "inherit",
    }
  );
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH,
  });
  try {
    await expect
      .poll(
        async () => {
          try {
            return (await fetch(base + "/en/login")).status;
          } catch {
            return 0;
          }
        },
        { timeout: 15_000 }
      )
      .toBe(200);

    await withPage(browser, async (page) => {
      const state = await mockApi(page, { rejectQuota: true });
      await page.goto(base + stepUrl("topics"));
      await page.getByRole("checkbox", { name: "Topic A" }).check();
      await expect(page).toHaveURL(/topics\?topics=a$/);
      await page.reload();
      await expect(
        page.getByRole("checkbox", { name: "Topic A" })
      ).toBeChecked();
      await page.getByRole("button", { name: "Next" }).click();
      await expect(page).toHaveURL(/questions\?topics=a$/);
      const quotaCalls = state.quotaCalls;
      const planCalls = state.planCalls.length;
      let respond;
      state.planDelay = new Promise((resolve) => {
        respond = resolve;
      });
      await page.getByRole("button", { name: "Start generation" }).click();
      await expect(page).toHaveURL(/topics\?error=quota_exceeded&topics=a$/);
      await expect
        .poll(() => state.planCalls.length)
        .toBeGreaterThan(planCalls);
      await expect.poll(() => state.quotaCalls).toBeGreaterThan(quotaCalls);
      const next = page.getByRole("button", { name: "Next" });
      await expect(next).toBeDisabled();
      respond();
      await expect(
        page.getByText(/Not enough generations for the selected volume/)
      ).toBeVisible();
      await expect(next).toBeDisabled();
      assert.deepEqual(state.planCalls.at(-1), { topic_ids: ["a"] });
    });

    await withPage(browser, async (page) => {
      const state = await mockApi(page);
      await page.goto(base + stepUrl("questions") + "?topics=a");
      const email = page.getByRole("checkbox", { name: /email notification/ });
      await email.check();
      await expect.poll(() => state.me.notify_email).toBe(true);
      await page.getByRole("link", { name: "Back" }).click();
      await page.getByRole("button", { name: "Next" }).click();
      await expect(email).toBeChecked();
      await page.getByRole("radio", { name: "Advanced" }).check();
      await page.getByRole("button", { name: "Start generation" }).click();
      await expect(page).toHaveURL(/progress\?topics=a$/);
      await page.getByRole("link", { name: "Back to materials" }).click();
      await page.getByRole("link", { name: "Another material", exact: true }).click();
      await page.getByRole("checkbox", { name: "Topic A" }).check();
      await page.getByRole("button", { name: "Next" }).click();
      await expect(page.getByRole("radio", { name: "Advanced" })).toBeChecked();
      await page.getByRole("button", { name: "Start generation" }).click();
      await expect(page).toHaveURL(
        new RegExp(`${otherDocument}/progress\\?topics=a$`)
      );
      assert.equal(state.statuses[otherDocument], "generating");
    });

    await withPage(browser, async (page) => {
      await mockApi(page, {
        statuses: { [documentId]: "failed" },
        latestGeneration: null,
        parts: [{ id: firstPart, index: 0, title: "Previous part", status: "failed" }],
      });
      await page.goto(base + stepUrl("progress") + "?topics=a");
      await expect(
        page.getByRole("heading", { name: "Latest generation result unavailable" })
      ).toBeVisible();
      await expect(page.getByText(/generation credits? refunded/)).toHaveCount(0);
      await page.getByRole("link", { name: "Return to topic selection" }).click();
      await expect(page).toHaveURL(base + stepUrl("topics") + "?topics=a");
      await expect(page.getByRole("checkbox", { name: "Topic A" })).toBeChecked();
    });

    await withPage(browser, async (page) => {
      const state = await mockApi(page, {
        statuses: { [documentId]: "done" },
        materialId: documentId,
        latestGeneration: { start_index: 0, outcome: "succeeded", refunded_credits: 0 },
        parts: [{ id: firstPart, index: 0, title: "Previous part", status: "published" }],
      });
      const completed = page.getByRole("heading", { name: "Generation complete" });
      await page.goto(base + stepUrl("progress"));
      await expect(completed).toBeVisible();

      state.statuses[documentId] = "generating";
      state.latestGeneration = { start_index: 1, outcome: "generating", refunded_credits: 0 };
      state.parts.push({ id: secondPart, index: 1, title: "New part", status: "queued" });
      const documentCalls = state.documentCalls;
      let respond;
      state.documentDelay = new Promise((resolve) => {
        respond = resolve;
      });
      try {
        await page.getByRole("link", { name: "Back to materials" }).click();
        await page.getByRole("link", { name: "Another material", exact: true }).click();
        await expect(page).toHaveURL(base + stepUrl("progress"));
        await expect.poll(() => state.documentCalls).toBeGreaterThan(documentCalls);
        await expect(completed).toHaveCount(0);
      } finally {
        respond();
      }
      await expect(page.getByText("New part", { exact: true })).toBeVisible();
      await expect(page.getByText("Queued", { exact: true })).toBeVisible();
      await expect(completed).toHaveCount(0);
    });

    for (const outcome of ["partial", "failed", "success"]) {
      await stopFixture();
      upstreamPort = await spawnFixture(upstreamPort);
      await withPage(browser, async (page) => {
        const parts = [
          {
            id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
            index: 0,
            title: "Earlier part",
            status: outcome === "failed" ? "published" : "failed",
          },
          { id: firstPart, index: 1, title: "First part", status: "queued" },
          { id: secondPart, index: 2, title: "Second part", status: "queued" },
        ];
        const state = await mockApi(page, {
          statuses: { [documentId]: "generating" },
          materialId: documentId,
          latestGeneration: { start_index: 1, outcome: "generating", refunded_credits: 0 },
          parts,
        });
        if (outcome === "failed") {
          await page.goto(base + "/en/materials");
          await page.getByRole("link", { name: "Another material", exact: true }).click();
          await expect(page).toHaveURL(base + stepUrl("progress"));
          await expect(page.getByText("First part", { exact: true })).toBeVisible();
        } else {
          await page.goto(base + stepUrl("progress") + "?topics=a");
        }
        await expect.poll(() => fixture.requests.length).toBeGreaterThan(0);
        const status = "done";
        const refunded = { partial: 1, failed: 2, success: 0 }[outcome];
        state.latestGeneration = {
          start_index: 1,
          outcome: outcome === "success" ? "succeeded" : outcome,
          refunded_credits: refunded,
        };
        state.parts = [
          parts[0],
          {
            ...parts[1],
            status: outcome === "failed" ? "failed" : "published",
          },
          {
            ...parts[2],
            status: outcome === "success" ? "published" : "failed",
          },
        ];
        state.statuses[documentId] = status;
        if (outcome !== "success") {
          fixture.send({
            id: "1:3-0",
            event: "error",
            part_id: secondPart,
            stage: "failed",
            message: "Second part failed",
          });
        }
        fixture.send({
          id: "1:4-0",
          event: "document_done",
          stage: status,
          message: "Run ended",
        });
        await expect(page.getByText("Run ended")).toBeVisible();
        const title = {
          partial: "Generation completed with failures",
          failed: "Generation failed",
          success: "Generation complete",
        }[outcome];
        const assertOutcome = async (selection) => {
          await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
          const refund = page.getByText(/^\d+ generation credits? refunded$/);
          const retry = page.getByRole("link", { name: "Return to topic selection" });
          if (refunded) {
            await expect(refund).toHaveText(`${refunded} generation credit${refunded > 1 ? "s" : ""} refunded`);
            await expect(retry).toHaveAttribute("href", stepUrl("topics") + selection);
          } else {
            await expect(refund).toHaveCount(0);
            await expect(retry).toHaveCount(0);
          }
          await expect(page.getByText("Parts from earlier generations", { exact: true })).toBeVisible();
          await expect(page.getByRole("link", { name: "Open study guide" })).toHaveCount(
            outcome === "success" ? 2 : 1
          );
        };
        await assertOutcome(outcome === "failed" ? "" : "?topics=a");
        const alternateUrl = outcome === "failed" ? "?topics=a" : "";
        await page.goto(base + stepUrl("progress") + alternateUrl);
        await assertOutcome(alternateUrl);
        await page.goto(base + stepUrl("progress") + "?topics=a&run=stale.99");
        await assertOutcome("?topics=a");
      });
    }

    for (const signal of ["SIGTERM", "SIGKILL"]) {
      await stopFixture();
      upstreamPort = await spawnFixture(upstreamPort, [firstEvent]);
      await withPage(browser, async (page) => {
        await mockApi(page, { statuses: { [documentId]: "generating" } });
        await page.goto(base + stepUrl("progress"));
        await expect(page.getByRole("log").getByText(firstEvent.message)).toHaveCount(1);
        await stopFixture(signal);
        await spawnFixture(upstreamPort, [firstEvent, secondEvent]);
        await expect(page.getByRole("log").getByText(secondEvent.message)).toHaveCount(1, {
          timeout: 35_000,
        });
        await expect(page.getByRole("log").getByText(firstEvent.message)).toHaveCount(1);
        assert.ok(fixture.requests.includes(firstEvent.id));
      });
    }

    await withPage(browser, async (page) => {
      await mockApi(page, {
        statuses: { [documentId]: "failed", [otherDocument]: "failed" },
        errorCode: "gdocs_not_public",
      });
      await page.goto(base + stepUrl("topics"));
      await expect(page).toHaveURL(/upload\?document=/);
      await expect(
        page.getByText(/Allow access to the Google Doc/)
      ).toBeVisible();
      await page.goto(base + "/en/materials");
      await page.getByRole("link", { name: "Another material", exact: true }).click();
      await expect(page).toHaveURL(
        new RegExp(`upload\\?document=${otherDocument}$`)
      );
      await expect(
        page.getByText(/Allow access to the Google Doc/)
      ).toBeVisible();
    });

    for (const locale of ["ru", "en"]) {
      await withPage(browser, async (page) => {
        await mockApi(page);
        await page.goto(base + `/${locale}/upload`);
        await page.getByRole("link", { name: locale === "ru" ? "Назад" : "Back", exact: true }).click();
        await expect(page).toHaveURL(base + `/${locale}/materials`);
      });
    }
    await withPage(browser, async (page) => {
      await page.clock.install();
      await page.goto(`http://127.0.0.1:${upstreamPort}/prototype/`);
      const beginParsing = async () => {
        await page.locator("#gdocsUrl").fill("https://docs.google.com/document/d/example/edit");
        await page.locator("#btnImport").click();
      };
      await beginParsing();
      await page.locator("#btnCancelParsing").click();
      await page.locator("#btnBackToE1").click();
      await page.clock.runFor(4500);
      await expect(page.locator("#screen-e1")).toBeVisible();
      await page.getByRole("button", { name: "Загрузить материал" }).click();
      await beginParsing();
      await page.clock.runFor(4500);
      await expect(page.locator("#btnParsingNext")).toBeVisible();
      await page.locator("#btnParsingNext").click();
      await expect(page.locator("#screen-e3")).toBeVisible();
      await page.locator(".topic-checkbox").first().check();
      await page.locator("#scenario-quota-ok").uncheck();
      await expect(page.locator("#planStatus")).toHaveText("Пересчитываем план…");
      await page.clock.runFor(350);
      await expect(page.locator("#e3QuotaText")).toContainText("Недостаточно генераций");
      await expect(page.locator("#btnE3Next")).toBeDisabled();
      await page.locator("#scenario-quota-ok").check();
      await page.locator("#scenario-race-condition").check();
      await page.clock.runFor(350);
      await page.locator("#btnE3Next").click();
      await expect(page.locator("#screen-e4")).toBeVisible();
      await page.locator("#btnE4Start").click();
      await expect(page.locator("#screen-e3")).toBeVisible();
      await expect(page.locator("#urlDisplay")).toContainText("?error=quota_exceeded&topics=");
      await expect(page.locator(".topic-checkbox").first()).toBeChecked();
      await expect(page.locator("#btnE3Next")).toBeDisabled();
    });
    console.log(
      "Wizard smoke passed, including quota recovery, outcomes, SSE resume and the prototype."
    );
  } finally {
    await browser.close();
    start.kill();
    await stopFixture();
  }
}

if (process.argv[2] === "--fixture") {
  startFixture(Number(process.argv[3]), JSON.parse(process.argv[4]));
} else {
  await run();
}
