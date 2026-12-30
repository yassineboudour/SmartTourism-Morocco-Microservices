import assert from 'node:assert/strict';
import { createHttpClient } from '../src/services/http.ts';
import { healthSummary, parseHealth } from '../src/services/health.ts';

const get = createHttpClient(process.env.EXPO_PUBLIC_API_URL);
const health = parseHealth(await get('/api/v1/health'));
const preview = await get('/api/v1/places?limit=8');
assert.ok(preview.total >= preview.items.length && preview.items.length > 0);
const detail = await get(`/api/v1/places/${preview.items[0].place_id}`);
assert.equal(detail.place_id, preview.items[0].place_id);
assert.equal(typeof detail.description, 'string');
console.log(JSON.stringify({ health, connection: healthSummary(health),
  total: preview.total, preview: preview.items.length, verified_place_id: detail.place_id }, null, 2));
