import assert from 'node:assert/strict';
import { api } from '../src/services/api.ts';
import { catalogueQuery, mergePage } from '../src/services/catalogue.ts';

const options = await api.catalogueFilters();
assert.ok(options.categories.includes('Musée') && options.categories.includes('Jardin'));
assert.ok(options.cities.includes('Rabat'));
const first = await api.places(undefined, { limit: 20, offset: 0 });
const second = await api.places(undefined, { limit: 20, offset: 20 });
assert.equal(first.total, 2952);
const merged = mergePage(first.items, second, false);
assert.equal(merged.items.length, 40);
assert.ok(first.items.some(p => p.description_excerpt));
const request = (q, category = '', city = '') => api.places(undefined, catalogueQuery(q, category, city));
const [bahia, rabat, museums, gardens, combined, nothing] = await Promise.all([
  request('bAhIa'), request('Rabat'), request('', 'Musée'), request('', 'Jardin'),
  request('Rabat', 'Musée'), request('zqzqzznotouristic'),
]);
assert.ok(bahia.items.some(p => p.place_id === 70));
assert.ok(rabat.total && rabat.items.every(p => p.city === 'Rabat'));
assert.ok(museums.total && museums.items.every(p => p.category === 'Musée'));
assert.ok(gardens.total && gardens.items.every(p => p.category === 'Jardin'));
assert.ok(combined.total && combined.items.every(p => p.city === 'Rabat' && p.category === 'Musée'));
assert.equal(nothing.total, 0);
const detail = await api.place(70);
assert.ok(detail.description && detail.sources.length);
await assert.rejects(api.place(99999999), { status: 404 });
console.log(JSON.stringify({ ...options, total: first.total, paginated: merged.items.length,
  Bahia: bahia.total, Rabat: rabat.total, museums: museums.total, gardens: gardens.total,
  RabatMuseums: combined.total, empty: nothing.total, detail: detail.place_id }));
