import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { test } from "node:test";

const upstreamCode = `
  const http = require("node:http");
  const port = Number(process.argv[1]);
  const restarted = process.argv[2] === "true";
  http.createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    if (url.pathname !== "/api/v1/documents/test/events") {
      response.writeHead(404).end();
      return;
    }
    const cursor = url.searchParams.get("last_event_id");
    response.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
    });
    const frames = [["1-0", "stage"], ["2-0", "part_ready"], ["3-0", "document_done"]];
    for (const [id, event] of frames.slice(0, restarted ? 3 : 1)) {
      if (!cursor || id > cursor) {
        response.write("id: " + id + "\\nevent: " + event + "\\ndata: {}\\n\\n");
      }
    }
    if (restarted) response.end();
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

test(
  "Next dev proxy ends an interrupted SSE response and forwards the resume cursor",
  {
    timeout: 45_000,
  },
  async (t) => {
    const upstream = await start(
      t,
      ["-e", upstreamCode, "0", "false"],
      /upstream port (\d+)/
    );
    const next = await start(
      t,
      [
        "node_modules/next/dist/bin/next",
        "dev",
        "--hostname",
        "127.0.0.1",
        "--port",
        "0",
      ],
      /http:\/\/127\.0\.0\.1:(\d+)/,
      {
        ...process.env,
        API_INTERNAL_URL: `http://127.0.0.1:${upstream.port}`,
        NEXT_TELEMETRY_DISABLED: "1",
      }
    );
    const url = `http://127.0.0.1:${next.port}/api/v1/documents/test/events`;
    const response = await fetch(url, { signal: AbortSignal.timeout(25_000) });
    assert.equal(response.status, 200);
    const reader = response.body.getReader();
    const firstFrame = await reader.read();
    assert.match(
      new TextDecoder().decode(firstFrame.value),
      /id: 1-0\nevent: stage/
    );

    await stop(upstream.child, "SIGKILL");
    await start(
      t,
      ["-e", upstreamCode, String(upstream.port), "true"],
      /upstream port (\d+)/
    );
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

    const replay = await fetch(`${url}?last_event_id=1-0`, {
      signal: AbortSignal.timeout(5_000),
    });
    assert.equal(replay.status, 200);
    const frames = await replay.text();
    assert.deepEqual(
      [...frames.matchAll(/^id: (.+)$/gm)].map((match) => match[1]),
      ["2-0", "3-0"]
    );
  }
);
