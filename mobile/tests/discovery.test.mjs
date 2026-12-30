import assert from 'node:assert/strict';
import test from 'node:test';
import { loadDiscovery } from '../src/services/api.ts';
import { categories, greeting, placeHref, placesPath, quickLinks, searchParams, teaser } from '../src/services/discovery.ts';

test('guest and signed-in greetings, and known navigation destinations', () => {
  assert.equal(greeting(), 'Bienvenue');
  assert.equal(greeting(' Salma '), 'Bonjour, Salma');
  assert.deepEqual(quickLinks.map(link => link.path), ['/trip', '/travel', '/explore', '/map', '/recommendations', '/assistant']);
  assert.deepEqual(placeHref(70), { pathname: '/places/[id]', params: { id: '70' } });
});

test('search sends known cities and names through the correct API filters', () => {
  assert.deepEqual(searchParams('  Rabat '), { city: 'Rabat' });
  assert.deepEqual(searchParams(' الرباط '), { city: 'Rabat' });
  assert.deepEqual(searchParams(' Palais Bahia '), { q: 'Palais Bahia' });
  assert.equal(searchParams('   '), null);
  const url = new URL(placesPath({ ...searchParams('Palais & jardin'), category: categories[1].value }), 'https://example.test');
  assert.equal(url.searchParams.get('q'), 'Palais & jardin');
  assert.equal(url.searchParams.get('category'), 'Musée');
});

test('discovery remains bounded, preserves order and can be refreshed', async () => {
  let generation = 0;
  const signal = new AbortController().signal;
  const source = {
    places: async (received, filters) => {
      assert.equal(received, signal);
      assert.equal(filters.limit, 4);
      return { items: [{ place_id: ++generation, description_excerpt: 'Description du corpus.' }, { place_id: 70 }] };
    },
  };
  assert.deepEqual(await loadDiscovery(signal, source), [
    { place_id: 1, description_excerpt: 'Description du corpus.', description: 'Description du corpus.' },
    { place_id: 70, description: '' },
  ]);
  assert.equal((await loadDiscovery(signal, source))[0].place_id, 2);
  assert.ok(teaser('mot '.repeat(60)).endsWith('…'));
});

test('discovery propagates catalogue errors and handles empty results', async () => {
  const signal = new AbortController().signal;
  await assert.rejects(loadDiscovery(signal, { places: async () => { throw Error('offline'); } }), /offline/);
  assert.deepEqual(await loadDiscovery(signal, { places: async () => ({ items: [] }) }), []);
});
