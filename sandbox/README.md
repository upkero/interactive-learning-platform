# Widget sandbox (story 1.11)

`POST /run` accepts either a declarative `widget_program` (`grasp-json` v2)
or legacy `source_tsx`, plus 1–3 `param_sets`, `mode`, `labels`, `locale`,
and an optional `viewport` (defaults to 800×500). Compilation, validation, and
render errors return HTTP 200 with `ok: false`. A successful run returns
`widget_program` or `compiled_js`, along with `console_errors`, base64-encoded
PNG `screenshots`, and `timings`. Invalid requests receive
400 and bodies over 512 KiB receive 413. The worker sends `[{}]` for a widget
without parameters. Viewport bounds are 1–1920 pixels wide and 1–1080 high.

At most two requests execute concurrently and eight can wait. A full queue
returns HTTP 503 with `error: "busy"`. The 30-second deadline starts when
Fastify receives the request and covers the body, queue, compilation and render.
Expiry returns HTTP 504 with `error: "timeout"` and removes any queued work.
Active work is cancelled and holds its slot until cleanup finishes.

The sandbox image builds the shared `@grasp/widget-host` package from the
same checkout and serves its `dist` directory under `/host/`. For a local
run, set `SANDBOX_PUBLIC_DIR` to a built directory that contains
`host.html` and `assets/`. The page exposes `__graspHarness` for Playwright;
in an iframe, it receives `grasp:init` over a `MessageChannel` and uses
`sandbox="allow-scripts"`.

Fastify and the host's nginx use the shared CSP function. The top-level
harness denies embedding, while the iframe host allows its configured
application origin. Chromium reports CSP-blocked URLs to the runner, and
context routing handles requests that reach the network layer.

In Compose only the worker and sandbox join `sandbox_net` (`internal: true`).
The sandbox has no published ports and uses the Playwright v1.65 seccomp
profile (`infra/playwright-seccomp.json`) so Chromium's sandbox stays enabled.
Never add `--no-sandbox` or connect the sandbox to the default network.

Checks: `pnpm --filter sandbox test` checks compilation and queue limits;
`pnpm --filter sandbox build` compiles TypeScript. The CI `sandbox-integration`
job builds the sandbox and worker images, verifies browser screenshots and
failure recovery, and checks `/health`, rendering, a runtime error, HTTP deadline,
and recovery through the worker's HTTP adapter on an internal network. It also
checks queue overflow with 12 simultaneous requests, reports peak memory under
the container's cgroup limits, and confirms external HTTPS is unreachable.
