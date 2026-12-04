import { chromium, type Browser, type BrowserContext } from 'playwright';
import type { InitMessage, WidgetToHost } from '@grasp/primitives/widget-protocol';
import type { RunRequest, RunResponse } from './schema.js';

declare global {
  interface Window {
    __graspHarness: {
      outbox: WidgetToHost[];
      init(message: InitMessage): Promise<void>;
    };
  }
}

type RunnerContext = Pick<BrowserContext, 'route' | 'newPage' | 'newCDPSession' | 'close'>;
type RunnerBrowser = Pick<Browser, 'isConnected' | 'close'> & {
  newContext(options: Parameters<Browser['newContext']>[0]): Promise<RunnerContext>;
  on(event: 'disconnected', listener: () => void): unknown;
};

const RUNS_PER_BROWSER = 200;

export class WidgetRunner {
  private browser: RunnerBrowser | null = null;
  private runs = 0;
  private active = 0;
  private launching: Promise<void> | null = null;
  private onDrained: (() => void) | null = null;

  constructor(
    private readonly origin: string,
    private readonly renderTimeoutMs = 5_000,
    private readonly launchBrowser: () => Promise<RunnerBrowser> = () => chromium.launch({ chromiumSandbox: true }),
  ) {}

  async run(req: RunRequest, widgetSource: string, signal: AbortSignal): Promise<RunResponse> {
    const browser = await this.acquireBrowser(signal);
    let context: RunnerContext | undefined;
    let closing: Promise<void> | undefined;
    const abort = () => {
      if (context) closing ??= context.close().catch(() => undefined);
    };
    const errors: string[] = [];
    const screenshots: string[] = [];
    const renderMs: number[] = [];
    try {
      signal.throwIfAborted();
      context = await browser.newContext({
        viewport: { width: req.viewport.w, height: req.viewport.h }, serviceWorkers: 'block',
      });
      signal.throwIfAborted();
      signal.addEventListener('abort', abort, { once: true });
      await context.route('**/*', (route) => {
        const url = route.request().url();
        // Parse the origin, never use startsWith: sandbox.example.attacker is not local.
        if (new URL(url).origin === this.origin) return route.continue();
        errors.push(`blocked request: ${url}`);
        return route.abort('blockedbyclient');
      });
      const page = await context.newPage();
      // A CSP rejection can occur before Playwright sees a request to route.
      const audit = await context.newCDPSession(page);
      audit.on('Audits.issueAdded', ({ issue }) => {
        const csp = issue.details.contentSecurityPolicyIssueDetails;
        if (csp?.blockedURL && !csp.isReportOnly &&
            csp.contentSecurityPolicyViolationType === 'kURLViolation') {
          errors.push(`blocked request: ${csp.blockedURL}`);
        }
      });
      await audit.send('Audits.enable');
      page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()); });
      page.on('pageerror', (error) => errors.push(`pageerror: ${error.message}`));
      await page.goto(`${this.origin}/host/host.html`, { waitUntil: 'load', timeout: this.renderTimeoutMs });
      const renders: { params: Record<string, unknown>; theme: 'light' | 'dark' }[] = [
        ...req.param_sets.map((params) => ({ params, theme: 'light' as const })),
        { params: req.param_sets[0], theme: 'dark' },
      ];
      let ready = true;
      for (const { params, theme } of renders) {
        const started = performance.now();
        const renderSignal = AbortSignal.any([signal, AbortSignal.timeout(this.renderTimeoutMs)]);
        const source = req.widget_program === undefined ? { code: widgetSource } : { program: widgetSource };
        const init: InitMessage = { type: 'grasp:init', ...source, params, mode: req.mode,
          labels: req.labels, theme, locale: req.locale };
        try {
          const from = await this.withDeadline(page.evaluate((message) => {
            const harness = window.__graspHarness;
            const index = harness.outbox.length;
            void harness.init(message);
            return index;
          }, init), renderSignal);
          const outcome = await this.withDeadline(page.waitForFunction(
            (start) => window.__graspHarness.outbox.slice(start)
              .find((message) => message.type === 'grasp:ready' || message.type === 'grasp:error') ?? null,
            from, { timeout: this.renderTimeoutMs },
          ).then((handle) => handle.jsonValue() as Promise<WidgetToHost>), renderSignal);
          if (outcome.type !== 'grasp:ready') {
            ready = false;
            errors.push(`grasp:error: ${outcome.type === 'grasp:error' ? outcome.message : 'not ready'}`);
            break;
          }
          const image = await this.withDeadline(page.screenshot({ type: 'png', timeout: this.renderTimeoutMs }), renderSignal);
          screenshots.push(image.toString('base64'));
        } catch (error) {
          ready = false;
          signal.throwIfAborted();
          errors.push(renderSignal.aborted ? 'timeout: no grasp:ready' :
            `render failed: ${error instanceof Error ? error.message : String(error)}`);
          break;
        } finally {
          renderMs.push(Math.round(performance.now() - started));
        }
      }
      const ok = ready && errors.length === 0;
      return {
        ok, compiled_js: req.widget_program === undefined ? widgetSource : null,
        ...(ok && req.widget_program !== undefined ? { widget_program: req.widget_program } : {}),
        console_errors: errors, screenshots, timings: { render_ms: renderMs },
      };
    } finally {
      signal.removeEventListener('abort', abort);
      abort();
      await closing;
      this.active -= 1;
      if (this.active === 0) this.onDrained?.();
    }
  }

  private async withDeadline<T>(operation: Promise<T>, signal: AbortSignal): Promise<T> {
    if (signal.aborted) throw signal.reason;
    let onAbort: (() => void) | undefined;
    try {
      return await Promise.race([
        operation,
        new Promise<T>((_, reject) => {
          onAbort = () => reject(signal.reason);
          signal.addEventListener('abort', onAbort, { once: true });
          if (signal.aborted) onAbort();
        }),
      ]);
    } finally {
      if (onAbort) signal.removeEventListener('abort', onAbort);
    }
  }

  private async acquireBrowser(signal: AbortSignal): Promise<RunnerBrowser> {
    while (true) {
      signal.throwIfAborted();
      if (this.launching) {
        await this.launching;
        continue;
      }
      if (this.browser?.isConnected() && this.runs < RUNS_PER_BROWSER) {
        this.runs += 1;
        this.active += 1;
        return this.browser;
      }
      this.launching = this.replaceBrowser();
      try {
        await this.launching;
      } finally {
        this.launching = null;
      }
    }
  }

  private async replaceBrowser(): Promise<void> {
    if (this.active > 0) {
      await new Promise<void>((resolve) => { this.onDrained = resolve; });
      this.onDrained = null;
    }
    await this.browser?.close().catch(() => undefined);
    const launched = await this.launchBrowser();
    this.browser = launched;
    launched.on('disconnected', () => { if (this.browser === launched) this.browser = null; });
    this.runs = 0;
  }

  async close(): Promise<void> {
    await this.browser?.close();
    this.browser = null;
  }
}
