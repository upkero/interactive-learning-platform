import Fastify, { type FastifyRequest } from 'fastify';
import fastifyStatic from '@fastify/static';
import { basename } from 'node:path';
import { compileWidget } from './compile.js';
import { WidgetRunner } from './runner.js';
import { runRequestSchema, type RunRequest, type RunResponse } from './schema.js';
import { config, HOST_CSP } from './config.js';

type Runner = Pick<WidgetRunner, 'run' | 'close'>;

type Deadline = {
  started: number;
  signal: AbortSignal;
  expired(): boolean;
};

export function createServer(
  runner: Runner = new WidgetRunner(config.origin),
  totalTimeoutMs = config.totalTimeoutMs,
) {
  const app = Fastify({ logger: true, bodyLimit: 512 * 1024 });
  const active = new Set<Promise<void>>();
  const queued = new Set<() => void>();
  const deadlines = new WeakMap<FastifyRequest, Deadline>();

  app.addHook('onClose', async () => {
    await Promise.all(active);
    await runner.close();
  });
  void app.register(fastifyStatic, {
    root: config.publicDir, prefix: '/host/',
    setHeaders: (res, path) => {
      if (basename(path) === 'host.html') res.setHeader('Content-Security-Policy', HOST_CSP);
    },
  });
  app.get('/health', async () => ({ status: 'ok' }));
  app.post<{ Body: RunRequest }>('/run', {
    schema: { body: runRequestSchema },
    onRequest: (request, reply, done) => {
      const started = performance.now();
      const controller = new AbortController();
      const expire = () => {
        controller.abort();
        if (!reply.sent && !reply.raw.destroyed) {
          if (!request.raw.complete) reply.header('connection', 'close');
          reply.code(504).send({
            error: 'timeout',
            timings: { total_ms: Math.round(performance.now() - started) },
          });
        }
      };
      const timer = setTimeout(expire, totalTimeoutMs);
      deadlines.set(request, {
        started,
        signal: controller.signal,
        expired() {
          if (!controller.signal.aborted && performance.now() - started >= totalTimeoutMs) expire();
          return controller.signal.aborted;
        },
      });
      reply.raw.once('finish', () => clearTimeout(timer));
      reply.raw.once('close', () => {
        clearTimeout(timer);
        if (!reply.raw.writableFinished) controller.abort();
      });
      done();
    },
  }, (request, reply) => {
    const deadline = deadlines.get(request)!;
    if (deadline.expired()) return reply;
    if (active.size >= config.concurrency && queued.size >= config.maxQueue) {
      return reply.code(503).send({ error: 'busy' });
    }

    const { signal, started } = deadline;
    const execute = async () => {
      if (deadline.expired()) return;
      try {
        const { widget_program, source_tsx } = request.body;
        const compiled = widget_program === undefined
          ? await compileWidget(source_tsx)
          : serializeProgram(widget_program);
        if (deadline.expired()) return;
        const result: RunResponse = compiled.ok
          ? await runner.run(request.body, compiled.code, signal)
          : { ok: false, compiled_js: null, console_errors: compiled.errors, screenshots: [], timings: {} };
        if (!deadline.expired()) {
          reply.send({ ...result, timings: { ...result.timings, total_ms: Math.round(performance.now() - started) } });
        }
      } catch (error) {
        if (!deadline.expired()) reply.send(error);
      }
    };
    const cancelQueued = () => { queued.delete(start); };
    const start = () => {
      queued.delete(start);
      signal.removeEventListener('abort', cancelQueued);
      // A deadline ends the HTTP response, but only completed work frees a slot.
      const task = execute().finally(() => {
        active.delete(task);
        queued.values().next().value?.();
      });
      active.add(task);
    };
    if (active.size < config.concurrency) {
      start();
    } else {
      queued.add(start);
      signal.addEventListener('abort', cancelQueued, { once: true });
    }
    return reply;
  });
  return app;
}

function serializeProgram(program: Record<string, unknown>):
  { ok: true; code: string } | { ok: false; errors: string[] } {
  try {
    const json = JSON.stringify(program);
    if (Buffer.byteLength(json) <= 32 * 1024) return { ok: true, code: json };
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
  }
  return { ok: false, errors: ['widget program exceeds the 32 KiB limit'] };
}
