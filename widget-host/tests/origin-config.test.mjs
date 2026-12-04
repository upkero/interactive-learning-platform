import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runInNewContext } from "node:vm";
import { widgetHostCsp } from "../src/csp.ts";

const script = fileURLToPath(new URL("../scripts/configure-widget-host.mjs", import.meta.url));
const appOrigin = "https://app.example:8443";

function configure(t, APP_ORIGIN, VITE_PARENT_ORIGINS) {
  const dir = mkdtempSync(join(tmpdir(), "grasp-origin-config-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const configPath = join(dir, "config.js");
  const result = spawnSync(process.execPath, [script, configPath], {
    encoding: "utf8",
    env: { ...process.env, APP_ORIGIN, VITE_PARENT_ORIGINS },
  });
  return { configPath, ...result };
}

for (const value of [
  "https://app.example:443",
  "http://app.example:80",
  "https://APP.example",
  "https://app.example:65536",
  "https://app..example",
]) {
  test(`startup rejects ${value} as an app or parent origin`, (t) => {
    const app = configure(t, value, value);
    assert.equal(app.status, 1);
    assert.match(app.stderr, /APP_ORIGIN must be a canonical HTTP\(S\) origin/);
    assert.equal(existsSync(app.configPath), false);

    const parents = configure(t, appOrigin, `${appOrigin},${value}`);
    assert.equal(parents.status, 1);
    assert.match(parents.stderr, /VITE_PARENT_ORIGINS must contain comma-separated canonical HTTP\(S\) origins/);
    assert.equal(existsSync(parents.configPath), false);
    assert.throws(() => widgetHostCsp(value), /APP_ORIGIN must be a canonical HTTP\(S\) origin/);
  });
}

test("startup requires the CSP app origin in the browser's parent allowlist", (t) => {
  const result = configure(t, appOrigin, "https://another.example");
  assert.equal(result.status, 1);
  assert.match(result.stderr, /VITE_PARENT_ORIGINS must include APP_ORIGIN/);
  assert.equal(existsSync(result.configPath), false);
});

test("startup generates the parent allowlist for the same origin as frame-ancestors", (t) => {
  const parentOrigins = `${appOrigin},http://127.0.0.1:4174`;
  const result = configure(t, appOrigin, parentOrigins);
  assert.equal(result.status, 0, result.stderr);
  const window = {};
  runInNewContext(readFileSync(result.configPath, "utf8"), { window });
  const allowlist = window.__GRASP_PARENT_ORIGINS__.split(",");
  const ancestor = widgetHostCsp(appOrigin).match(/frame-ancestors ([^;]+);/)?.[1];
  assert.equal(ancestor, appOrigin);
  assert.ok(allowlist.includes(ancestor));
  assert.deepEqual(allowlist, parentOrigins.split(",").map((origin) => new URL(origin).origin));
});
