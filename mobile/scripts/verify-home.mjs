import assert from 'node:assert/strict';
import { api, loadDiscovery } from '../src/services/api.ts';
import { categories, searchParams } from '../src/services/discovery.ts';

const signal = new AbortController().signal;
const featured = await loadDiscovery(signal);
assert.equal(featured.length, 4);
assert.ok(featured.every(place => place.description));
const names = await api.places(signal, searchParams('Bahia'));
assert.ok(names.items.some(place => place.place_id === 70));
const city = await api.places(signal, searchParams('Rabat'));
assert.ok(city.items.length && city.items.every(place => place.city === 'Rabat'));
for (const { value } of categories) {
  const result = await api.places(signal, { category: value });
  assert.ok(result.items.length && result.items.every(place => place.category === value));
}
assert.equal((await api.places(signal, { q: 'zqzqzznotouristic' })).total, 0);
assert.equal((await api.place(70, signal)).place_id, 70);
console.log(JSON.stringify({ featured: featured.map(place => place.place_id), search: names.total,
  confirmedRabat: city.total, categories: categories.map(item => item.value), empty: true }));
