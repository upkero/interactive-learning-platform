# Widget host

Set `VITE_PARENT_ORIGINS` to the comma-separated, exact application origins and `APP_ORIGIN` to the single trusted application origin when starting the production container. The container validates both values and refuses to start if they are missing or invalid. `VITE_PARENT_ORIGINS` may also be supplied at build time for a custom test server that does not serve the runtime configuration script. The host must be served from a separate origin and embedded with `sandbox="allow-scripts"`.

`pnpm --filter @grasp/widget-host build` produces `dist/`; the sandbox can copy this directory and serve `host.html` with the header returned by `widgetHostCsp(appOrigin)` from `src/csp.ts`. `ALLOWED_WIDGET_IMPORTS` from `@grasp/primitives/widget-protocol` is the compiler allowlist. Compiled widgets must replace these imports with accesses to `globalThis.__GRASP_DEPS__`.

When opened as a top-level page, the host exposes `window.__graspHarness.init(initMessage)` and `window.__graspHarness.outbox`. The same rendering code is used in the iframe and harness. The harness is intended for trusted automation; it is not an isolation boundary by itself.

The CI artifact `widget-host-dist` contains the complete `dist/` tree, including a safe empty `assets/config.js`. A harness serves the tree unchanged and applies `widgetHostCsp(appOrigin)` to `host.html`; it does not need a parent-origin list. The nginx container replaces the empty config at startup with the validated runtime list. Story 1.11 must copy this artifact and supply its own HTTP server and headers.
