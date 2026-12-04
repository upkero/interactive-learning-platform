import assert from 'node:assert/strict';
import { request as httpRequest } from 'node:http';
import { test } from 'node:test';
import { config } from './config.js';
import { WidgetRunner } from './runner.js';
import { createServer } from './server.js';
import type { RunResponse } from './schema.js';

const payload = { source_tsx: 'export default () => null', param_sets: [{}], mode: 'watch', labels: {}, locale: 'en' };
const success: RunResponse = { ok: true, compiled_js: 'js', console_errors: [], screenshots: [], timings: {} };
const testOptions = { timeout: 10_000 };

function send(app: ReturnType<typeof createServer>, body: object = payload) {
  return app.inject({ method: 'POST', url: '/run', payload: body });
}

async function within<T>(pending: PromiseLike<T>, label: string, ms = 2_500): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      pending,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error(`Timed out waiting for ${label}`)), ms);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function gatedRunner() {
  const started = [deferred<void>(), deferred<void>()];
  const gates = [deferred<void>(), deferred<void>()];
  const signals: AbortSignal[] = [];
  return {
    signals,
    started: Promise.all(started.map((entry) => entry.promise)),
    release() { for (const gate of gates) gate.resolve(); },
    async run(_request: unknown, _code: string, signal: AbortSignal) {
      const index = signals.push(signal) - 1;
      started[index]?.resolve();
      if (gates[index]) await within(gates[index].promise, 'release of runner', 5_000);
      return success;
    },
    async close() {},
  };
}

test('health, schema, CSP and compilation failure are handled without Chromium', testOptions, async () => {
  const fake = { run: () => { throw new Error('should not run'); }, close: async () => undefined };
  const app = createServer(fake);
  try {
    await within(app.ready(), 'server ready');
    assert.equal((await within(app.inject('/health'), 'health')).statusCode, 200);
    assert.ok((await within(app.inject('/host/host.html'), 'host')).headers['content-security-policy']);
    assert.equal((await within(send(app, { ...payload, param_sets: [] }), 'empty param_sets')).statusCode, 400);

    for (const viewport of [{ w: 0, h: 1 }, { w: 1, h: 0 }, { w: 1921, h: 1080 }, { w: 1920, h: 1081 }]) {
      assert.equal((await within(send(app, { ...payload, viewport }), 'invalid viewport')).statusCode, 400);
    }
    for (const viewport of [{ w: 1, h: 1 }, { w: 1920, h: 1080 }]) {
      const syntax = await within(send(app, { ...payload, viewport, source_tsx: '<' }), 'accepted viewport');
      assert.equal(syntax.statusCode, 200);
      assert.equal(syntax.json().ok, false);
      assert.equal(syntax.json().compiled_js, null);
    }
  } finally {
    await within(app.close(), 'server close');
  }
});

test('two runs execute and eight wait while extra requests get 503', testOptions, async () => {
  const runner = gatedRunner();
  const app = createServer(runner);
  try {
    await within(app.ready(), 'server ready');
    const active = Promise.all([send(app), send(app)]);
    await within(runner.started, 'two active runs');
    const queued = Promise.all(Array.from({ length: 8 }, () => send(app)));
    const overflow = await within(Promise.all([send(app), send(app)]), 'queue overflow');
    assert.deepEqual(overflow.map((reply) => reply.statusCode), [503, 503]);
    assert.equal(runner.signals.length, 2);
    runner.release();
    const results = [...await within(active, 'active replies'), ...await within(queued, 'queued replies')];
    assert.ok(results.every((reply) => reply.statusCode === 200));
    assert.equal(runner.signals.length, 10);
  } finally {
    runner.release();
    await within(app.close(), 'server close');
  }
});

test('expired requests leave the queue while timed-out runs still hold their slots during cleanup', testOptions, async () => {
  const runner = gatedRunner();
  const app = createServer(runner, 600);
  try {
    await within(app.ready(), 'server ready');
    const active = Promise.all([send(app), send(app)]);
    await within(runner.started, 'two active runs');
    const queued = Promise.all(Array.from({ length: 8 }, () => send(app)));
    const replies = [...await within(active, 'active deadlines'), ...await within(queued, 'queued deadlines')];
    for (const reply of replies) {
      assert.equal(reply.statusCode, 504);
      assert.equal(reply.json().error, 'timeout');
    }
    assert.ok(runner.signals.every((signal) => signal.aborted));
    assert.equal(runner.signals.length, 2);

    const next = Promise.all(Array.from({ length: 8 }, () => send(app)));
    const overflow = await within(send(app), 'overflow while cleanup is blocked');
    assert.equal(overflow.statusCode, 503);
    assert.equal(runner.signals.length, 2);
    runner.release();
    assert.ok((await within(next, 'replacement replies')).every((reply) => reply.statusCode === 200));
    assert.equal(runner.signals.length, 10);
  } finally {
    runner.release();
    await within(app.close(), 'server close');
  }
});

test('HTTP deadline includes time receiving the request body', testOptions, async () => {
  const app = createServer({
    run: () => { throw new Error('incomplete body must not reach runner'); },
    close: async () => undefined,
  }, 200);
  const started = deferred<{ status: number | undefined; connection: string | undefined }>();
  const address = await within(app.listen({ host: '127.0.0.1', port: 0 }), 'server listening');
  const req = httpRequest(`${address}/run`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'content-length': '100' },
  }, (reply) => {
    reply.resume();
    reply.once('end', () => started.resolve({ status: reply.statusCode, connection: reply.headers.connection }));
    reply.on('error', started.reject);
  });
  req.on('error', started.reject);
  try {
    req.write('{');
    assert.deepEqual(await within(started.promise, 'HTTP timeout before body completion'),
      { status: 504, connection: 'close' });
    assert.equal((await within(app.inject('/health'), 'health after timeout')).statusCode, 200);
  } finally {
    req.destroy();
    await within(app.close(), 'server close');
  }
});

test('deadline during browser launch replies before launch ends and skips context creation', testOptions, async () => {
  const launched = deferred<void>();
  const release = deferred<void>();
  let contexts = 0;
  let calls = 0;
  const widgetRunner = new WidgetRunner(config.origin, 5_000, async () => {
    launched.resolve();
    await within(release.promise, 'browser launch release', 5_000);
    return {
      isConnected: () => true,
      on: () => undefined,
      close: async () => undefined,
      newContext: async () => { contexts++; throw new Error('late context'); },
    };
  });
  const app = createServer({
    run: (...args) => ++calls <= 2 ? widgetRunner.run(...args) : Promise.resolve(success),
    close: () => widgetRunner.close(),
  }, 600);
  try {
    await within(app.ready(), 'server ready');
    const pending = Promise.all([send(app), send(app)]);
    await within(launched.promise, 'browser launch started');
    assert.deepEqual((await within(pending, 'HTTP deadline during launch')).map((reply) => reply.statusCode), [504, 504]);
    assert.equal(calls, 2);
    const next = send(app);
    release.resolve();
    assert.equal((await within(next, 'next request')).statusCode, 200);
    assert.equal(contexts, 0);
  } finally {
    release.resolve();
    await within(app.close(), 'server close');
  }
});

test('the 200th run drains before concurrent callers share a replacement browser', testOptions, async () => {
  const lastContextStarted = deferred<void>();
  const finishLastContext = deferred<void>();
  const closeStarted = deferred<void>();
  const finishClose = deferred<void>();
  const contextProbe = new Error('test context reached');
  let launches = 0;
  let closing = false;
  let oldContexts = 0;
  let newContexts = 0;
  const context = {
    route: async () => { throw contextProbe; },
    newPage: async () => { throw new Error('the context probe must stop before newPage'); },
    newCDPSession: async () => { throw new Error('the context probe must stop before newCDPSession'); },
    close: async () => undefined,
  };
  const oldBrowser = {
    isConnected: () => true,
    on: () => undefined,
    async newContext() {
      assert.equal(closing, false, 'must not open a context on the closing browser');
      oldContexts++;
      if (oldContexts === 200) {
        return {
          ...context,
          async route() {
            lastContextStarted.resolve();
            await within(finishLastContext.promise, 'finish last old context');
            throw contextProbe;
          },
        };
      }
      return context;
    },
    async close() {
      closing = true;
      closeStarted.resolve();
      await within(finishClose.promise, 'finish browser rotation', 5_000);
    },
  };
  const replacement = {
    isConnected: () => true,
    on: () => undefined,
    async newContext() { newContexts++; return context; },
    close: async () => undefined,
  };
  const runner = new WidgetRunner(config.origin, 5_000, async () => (++launches === 1 ? oldBrowser : replacement));
  const run = () => runner.run({ ...payload, mode: 'watch', viewport: { w: 800, h: 500 } },
    'test', new AbortController().signal);
  try {
    for (let index = 0; index < 199; index++) {
      await within(assert.rejects(run(), contextProbe), 'run before browser rotation');
    }
    const last = assert.rejects(run(), contextProbe);
    await within(lastContextStarted.promise, '200th context starts');
    const first = assert.rejects(run(), contextProbe);
    try {
      await new Promise<void>((resolve) => setImmediate(resolve));
      assert.equal(oldContexts, 200);
      assert.equal(closing, false, 'the active old context must finish before closing Chromium');
      finishLastContext.resolve();
      await within(last, 'last run on previous browser');
      await within(closeStarted.promise, 'browser rotation begins');
      const second = assert.rejects(run(), contextProbe);
      finishClose.resolve();
      await within(Promise.all([first, second]), 'both runs use the replacement browser');
      assert.deepEqual({ launches, oldContexts, newContexts }, { launches: 2, oldContexts: 200, newContexts: 2 });
    } finally {
      finishLastContext.resolve();
      finishClose.resolve();
      await within(Promise.allSettled([first, last]), 'runs settle');
    }
  } finally {
    await within(runner.close(), 'runner close');
  }
});
