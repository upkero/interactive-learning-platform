import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isHostToWidget, isWidgetToHost, ALLOWED_WIDGET_IMPORTS } from '../../primitives/src/widget-protocol.ts';
import { nginxConfig, widgetHostCsp } from '../src/csp.ts';
import { readFileSync } from 'node:fs';

test('validates message fields before accepting messages', () => {
  const init = { type: 'grasp:init', code: 'export default () => null', params: null, mode: 'watch', labels: { hello: 'Hello' }, theme: 'light', locale: 'en' };
  assert.equal(isHostToWidget(init), true);
  for (const patch of [{ code: 4 }, { params: undefined, labels: [] }, { mode: 'other' }, { labels: { x: 1 } }, { theme: 'blue' }, { locale: '' }]) {
    assert.equal(isHostToWidget({ ...init, ...patch }), false);
  }
  assert.equal(isHostToWidget({ type: 'grasp:theme', theme: 'dark' }), true);
  const update = { type: 'grasp:update', params: { value: 2 }, mode: 'steps', labels: { hello: 'Hi' }, locale: 'ru' };
  assert.equal(isHostToWidget(update), true);
  for (const patch of [{ mode: 'bad' }, { labels: null }, { locale: '' }]) {
    assert.equal(isHostToWidget({ ...update, ...patch }), false);
  }
  const { params, ...missingParams } = update;
  assert.equal(isHostToWidget(missingParams), false);
  assert.equal(isWidgetToHost({ type: 'grasp:resize', height: Infinity }), false);
  assert.equal(isWidgetToHost({ type: 'grasp:resize', height: 300 }), true);
  assert.equal(isWidgetToHost({ type: 'grasp:state' }), false);
  assert.equal(isWidgetToHost({ type: 'unknown' }), false);
  assert.deepEqual(ALLOWED_WIDGET_IMPORTS, ['react', 'react/jsx-runtime', 'd3', '@grasp/primitives/ui']);
});
test('nginx template is generated from shared CSP', () => {
  assert.equal(readFileSync(new URL('../nginx/default.conf.template', import.meta.url), 'utf8'), nginxConfig());
  assert.match(widgetHostCsp('https://app.example.com'), /frame-ancestors https:\/\/app\.example\.com/);
  assert.throws(() => widgetHostCsp('https://app.example.com; connect-src *'));
});

test('standalone harness config does not grant parent origins', async () => {
  const { runInNewContext } = await import('node:vm');
  const config = readFileSync(new URL('../public/assets/config.js', import.meta.url), 'utf8');
  const window = {};
  runInNewContext(config, { window });
  assert.deepEqual(window, {});
});
