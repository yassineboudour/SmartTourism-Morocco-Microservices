import assert from 'node:assert/strict';
import test from 'node:test';
import { catalogueQuery, descriptionText, mapLink, mapPoint, mergePage, placeId } from '../src/services/catalogue.ts';
import { placesPath, placeHref } from '../src/services/discovery.ts';

test('home and explorer filters combine with an encoded offset', () => {
  const city = catalogueQuery(' Rabat ', 'Musée', '');
  assert.equal(city.city, 'Rabat');
  assert.equal(city.q, '');
  const q = catalogueQuery(' Bahia ', 'Château / fortification', 'Marrakech');
  const params = new URL(placesPath({ ...q, offset: 20 }), 'http://local.test').searchParams;
  assert.deepEqual(Object.fromEntries(params), { limit: '20', offset: '20', q: 'Bahia',
    category: 'Château / fortification', city: 'Marrakech' });
});

test('pagination deduplicates, advances the raw offset and resets on refresh', () => {
  const row = place_id => ({ place_id });
  const first = mergePage([], { offset: 0, total: 4, items: [row(1), row(2)] }, true);
  assert.equal(first.hasMore, true);
  assert.equal(first.next, 2);
  const more = mergePage(first.items, { offset: 2, total: 4, items: [row(2), row(3)] }, false);
  assert.deepEqual(more.items.map(x => x.place_id), [1, 2, 3]);
  assert.equal(more.hasMore, false);
  assert.equal(more.next, 4);
  assert.deepEqual(mergePage(more.items, { offset: 0, total: 0, items: [] }, true).items, []);
  assert.equal(mergePage([], { offset: 0, total: 4, items: [] }, false).hasMore, false);
});

test('detail refuses invalid routes and missing coordinates; map and description remain factual', () => {
  assert.equal(placeId(placeHref(70).params.id), 70);
  for (const input of ['0', '1e3', 'abc', ['70'], undefined]) assert.equal(placeId(input), null);
  assert.equal(mapPoint(null, -8), null);
  assert.equal(mapPoint(91, -8), null);
  const link = new URL(mapLink(mapPoint(31.6, -7.9)));
  assert.equal(link.searchParams.get('query'), '31.6,-7.9');
  assert.match(descriptionText(null), /Aucune description/);
  assert.equal(descriptionText(' Un jardin. '), 'Un jardin.');
});
