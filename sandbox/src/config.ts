import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { widgetHostCsp } from '@grasp/widget-host/csp';

export const config = {
  port: 3001,
  origin: process.env.SANDBOX_ORIGIN ?? 'http://127.0.0.1:3001',
  publicDir: resolve(process.env.SANDBOX_PUBLIC_DIR ?? resolve(dirname(fileURLToPath(import.meta.url)),
    '../../widget-host/dist')),
  concurrency: 2,
  maxQueue: 8,
  totalTimeoutMs: 30_000,
};

// The harness runs as a top-level document and does not need frame ancestors.
export const HOST_CSP = widgetHostCsp(null);
