import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { test } from "node:test";
import { chromium, expect } from "@playwright/test";
import { build } from "esbuild";

const streamPath = "/api/v1/documents/test/events";

const upstreamCode = `
  const http = require("node:http");
  const port = Number(process.argv[1]);
  const restarted = process.argv[2] === "true";
  const endReplay = process.argv[3] === "true";
  http.createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    if (url.pathname !== ${JSON.stringify(streamPath)}) {
      response.writeHead(404).end();
      return;
    }
    const cursor = url.searchParams.get("last_event_id");
    response.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
    });
    const frames = [["1:1-0", "stage"], ["1:2-0", "part_ready"], ["1:3-0", "document_done"]];
    for (const [id, event] of frames.slice(0, restarted ? 3 : 1)) {
      if (!cursor || id > cursor) {
        const data = JSON.stringify({
          type: event,
          message: event,
          ts: "2026-01-01T00:00:00Z",
        });
        response.write("id: " + id + "\\nevent: " + event + "\\ndata: " + data + "\\n\\n");
      }
    }
    if (restarted && endReplay) response.end();
  }).listen(port, "127.0.0.1", function () {
    console.log("upstream port " + this.address().port);
  });
`;

function start(t, args, pattern, env = process.env) {
  const child = spawn(process.execPath, args, { env });
  t.after(() => stop(child));
  return new Promise((resolve, reject) => {
    let output = "";
    child.stdout.on("data", (chunk) => {
      output += chunk;
      const match = pattern.exec(output);
      if (match) resolve({ child, port: Number(match[1]) });
    });
    child.stderr.on("data", (chunk) => (output += chunk));
    child.once("error", reject);
    child.once("exit", (code) =>
      reject(new Error(`Process exited (${code})\n${output}`))
    );
  });
}

async function stop(child, signal = "SIGTERM") {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const exited = once(child, "exit");
  child.kill(signal);
  await exited;
}

function startUpstream(t, port = 0, restarted = false, endReplay = true) {
  return start(
    t,
    ["-e", upstreamCode, String(port), String(restarted), String(endReplay)],
    /upstream port (\d+)/
  );
}

function startNext(t, upstreamPort) {
  return start(
    t,
    [
      "node_modules/next/dist/bin/next",
      "dev",
      "--hostname",
      "127.0.0.1",
      "--port",
      "0",
    ],
    /http:\/\/127\.0\.0\.1:(\d+)[\s\S]*Ready in/,
    {
      ...process.env,
      API_INTERNAL_URL: `http://127.0.0.1:${upstreamPort}`,
      NEXT_TELEMETRY_DISABLED: "1",
    }
  );
}

test(
  "Next dev proxy ends an interrupted SSE response and forwards the resume cursor",
  {
    timeout: 45_000,
  },
  async (t) => {
    const upstream = await startUpstream(t);
    const next = await startNext(t, upstream.port);
    const url = `http://127.0.0.1:${next.port}${streamPath}`;
    const response = await fetch(url, { signal: AbortSignal.timeout(25_000) });
    assert.equal(response.status, 200);
    const reader = response.body.getReader();
    const firstFrame = await reader.read();
    assert.match(
      new TextDecoder().decode(firstFrame.value),
      /id: 1:1-0\nevent: stage/
    );

    await stop(upstream.child, "SIGKILL");
    await startUpstream(t, upstream.port, true);
    let timer;
    try {
      await Promise.race([
        reader.read().then(({ done }) => assert.equal(done, true)),
        new Promise((_, reject) => {
          timer = setTimeout(
            () => reject(new Error("Proxy left the interrupted response open")),
            5_000
          );
        }),
      ]);
    } finally {
      clearTimeout(timer);
      await reader.cancel().catch(() => undefined);
    }

    const replayUrl = new URL(url);
    replayUrl.searchParams.set("last_event_id", "1:1-0");
    const replay = await fetch(replayUrl, {
      signal: AbortSignal.timeout(5_000),
    });
    assert.equal(replay.status, 200);
    const frames = await replay.text();
    assert.deepEqual(
      [...frames.matchAll(/^id: (.+)$/gm)].map((match) => match[1]),
      ["1:2-0", "1:3-0"]
    );
  }
);

test(
  "Chromium reconnects useEventStream through Next with the last accepted cursor",
  { timeout: 45_000 },
  async (t) => {
    const upstream = await startUpstream(t);
    const next = await startNext(t, upstream.port);
    const { outputFiles } = await build({
      entryPoints: ["tests/integration/fixtures/event-stream.tsx"],
      bundle: true,
      jsx: "automatic",
      define: {
        "process.env.NODE_ENV": JSON.stringify("production"),
        "process.env.NEXT_PUBLIC_API_ORIGIN": JSON.stringify(""),
      },
      write: false,
    });

    const browser = await chromium.launch({
      executablePath: process.env.CHROMIUM_EXECUTABLE_PATH,
    });
    t.after(() => browser.close());
    const page = await browser.newPage();
    const fixtureUrl = `http://127.0.0.1:${next.port}/sse-test-fixture`;
    // Serve only the test UI in Playwright. EventSource goes through Next.
    await page.route(fixtureUrl, (route) =>
      route.fulfill({ contentType: "text/html", body: '<div id="root"></div>' })
    );
    const isStream = (request) =>
      new URL(request.url()).pathname === streamPath;
    const requestCursor = (request) =>
      new URL(request.url()).searchParams.get("last_event_id");
    const cursors = [];
    page.on("request", (request) => {
      if (isStream(request)) cursors.push(requestCursor(request));
    });

    await page.goto(fixtureUrl);
    await page.addScriptTag({ content: outputFiles[0].text });
    const status = page.locator("#status");
    const cursor = page.locator("#cursor");
    const events = page.locator("#events");
    await expect(status).toHaveText("open");
    await expect(cursor).toHaveText("1:1-0");
    await expect(events).toHaveText('["stage:1:1-0"]');
    assert.deepEqual(cursors, [null]);

    await stop(upstream.child, "SIGKILL");
    await expect(status).toHaveText("reconnecting");
    await expect(cursor).toHaveText("1:1-0");

    // Keep the replay response open to verify it was closed by EventSource.
    const [closedRequest] = await Promise.all([
      page.waitForEvent("requestfailed", {
        predicate: async (request) =>
          isStream(request) &&
          request.failure()?.errorText === "net::ERR_ABORTED" &&
          (await request.response())?.status() === 200,
        timeout: 10_000,
      }),
      startUpstream(t, upstream.port, true, false),
    ]);
    assert.equal(requestCursor(closedRequest), "1:1-0");
    assert.ok(cursors.slice(1).every((cursor) => cursor === "1:1-0"));
    await expect(status).toHaveText("closed");
    await expect(cursor).toHaveText("1:3-0");
    await expect(events).toHaveText(
      '["stage:1:1-0","part_ready:1:2-0","document_done:1:3-0"]'
    );
  }
);
