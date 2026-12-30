import assert from 'node:assert/strict';
import test from 'node:test';
import { ApiError, createHttpClient } from '../src/services/http.ts';
import { healthSummary, parseHealth } from '../src/services/health.ts';

const healthy = { api: 'ok', status: 'ok', postgresql: true, ollama: true, recommender: true };

test('classifies healthy, AI unavailable and other degraded services', () => {
  assert.equal(healthSummary(parseHealth(healthy)), 'healthy');
  assert.equal(healthSummary(parseHealth({ ...healthy, status: 'degraded', ollama: false })), 'ai-unavailable');
  assert.equal(healthSummary(parseHealth({ ...healthy, status: 'degraded', postgresql: false })), 'degraded');
  assert.throws(() => parseHealth({ api: 'ok' }), { kind: 'payload' });
});

test('validates a public origin and reads FastAPI JSON', async () => {
  const get = createHttpClient('http://192.168.1.15:8000/', async (url, options) => {
    assert.equal(url, 'http://192.168.1.15:8000/api/v1/health');
    assert.equal(options.headers.Accept, 'application/json');
    return Response.json(healthy);
  });
  assert.deepEqual(parseHealth(await get('/api/v1/health')), healthy);
  for (const url of [undefined, 'file:///tmp/test', 'http://user:private@host', 'http://host/path']) {
    await assert.rejects(createHttpClient(url)('/api/v1/health'), { kind: 'config' });
  }
});

test('distinguishes HTTP failures, transport failures and invalid JSON', async () => {
  await assert.rejects(createHttpClient('http://host', async () => new Response(null, { status: 503 }))('/api/v1/health'),
    error => error instanceof ApiError && error.kind === 'http' && error.status === 503);
  await assert.rejects(createHttpClient('http://host', async () => { throw new TypeError(); })('/api/v1/health'),
    { kind: 'network' });
  await assert.rejects(createHttpClient('http://host', async () => new Response('bad json'))('/api/v1/health'),
    { kind: 'payload' });
});

test('supports a request-specific timeout without changing the default client', async () => {
  const client = createHttpClient('http://host', (_url, options) => new Promise((_resolve, reject) => {
    options.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
  }));
  await assert.rejects(client('/api/v1/assistant/conversation', undefined, { timeoutMs: 5 }), { kind: 'timeout' });
});

test('authenticated planner requests require TLS outside explicit LAN development', async () => {
  const client = createHttpClient('http://example.org', async () => { throw new Error('unexpected call'); });
  await assert.rejects(client('/api/v1/planner/trips', undefined,
    {headers: {authorization: 'Bearer fixture'}}), {kind:'config'});
  await assert.rejects(client('/api/v1/places/../auth/login'), {kind:'config'});
});
