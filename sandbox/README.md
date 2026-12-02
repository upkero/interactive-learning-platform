# Widget sandbox (story 1.11)

`POST /run` accepts `source_tsx`, 1–3 `param_sets`, `mode`, `labels`, `locale`,
and an optional `viewport` (defaults to 800×500). Compilation and render errors are
HTTP 200 with `ok: false`. A run result has `compiled_js`, `console_errors`,
base64-encoded PNG `screenshots`, and `timings`. Invalid requests receive
400 and bodies over 512 KiB receive 413. The worker sends `[{}]` for a widget
without parameters. Viewport bounds are 1–1920 pixels wide and 1–1080 high.

At most two requests execute concurrently and eight can wait. A full queue
returns HTTP 503 with `error: "busy"`. The 30-second deadline starts when
Fastify receives the request and covers the body, queue, compilation and render.
Expiry returns HTTP 504 with `error: "timeout"` and removes any queued work.
Active work is cancelled and holds its slot until cleanup finishes.

The sandbox image serves the provisional `widget-host` build included in
this branch. The page exposes `__graspHarness` for direct Playwright
initialization and supports `grasp:init` from a parent iframe. A production parent **must** use an iframe sandbox with `allow-scripts`
but **without** `allow-same-origin`. The host's CSP blocks external images and
reports attempted requests to the runner; the browser context separately
aborts requests that reach the network layer. Integration and render parity
with the shared 3.5.3 host depend on PR #35.

In Compose only the worker and sandbox join `sandbox_net` (`internal: true`).
The sandbox has no published ports and uses the Playwright v1.65 seccomp
profile (`infra/playwright-seccomp.json`) so Chromium's sandbox stays enabled.
Never add `--no-sandbox` or connect the sandbox to the default network.

Checks: `pnpm --filter sandbox test` checks compilation and queue limits;
`pnpm --filter sandbox build` compiles TypeScript. The CI `sandbox-integration`
job builds the sandbox and worker images, verifies browser screenshots and
failure recovery, and checks `/health`, rendering, a runtime error, HTTP deadline,
and recovery through the worker's HTTP adapter on an internal network. It also
checks that the sandbox cannot reach external HTTPS.
