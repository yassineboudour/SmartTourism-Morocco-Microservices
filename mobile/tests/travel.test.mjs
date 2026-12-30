import assert from 'node:assert/strict';
import test from 'node:test';
import { isTravelKind, mergeGovernmentPage, parseGovernmentPage, travelPath, travelSections }
  from '../src/services/travel.ts';

const row = { id: 1, source_file: 'official.csv', historical: true,
  freshness_note: 'Donnée historique à vérifier.', name: 'Atlas' };

test('travel navigation exposes four secondary sections and validates routes', () => {
  assert.deepEqual(travelSections.map(section => section.kind), ['hotels', 'agencies', 'guides', 'statistics']);
  assert.equal(isTravelKind('guides'), true);
  assert.equal(isTravelKind('booking'), false);
});

test('government search encodes filters and pagination', () => {
  assert.equal(travelPath('hotels', { q: 'Atlas & Spa', province: 'Fès', limit: 20, offset: 20 }),
    '/api/v1/travel/hotels?q=Atlas+%26+Spa&province=F%C3%A8s&limit=20&offset=20');
});

test('government payload requires historical provenance and pagination merges safely', () => {
  const first = parseGovernmentPage({ items: [row], total: 2, limit: 1, offset: 0 });
  const state = mergeGovernmentPage([], first, true);
  assert.deepEqual(state, { items: [row], total: 2, next: 1, hasMore: true });
  const second = parseGovernmentPage({ items: [row, { ...row, id: 2 }], total: 2, limit: 2, offset: 1 });
  assert.deepEqual(mergeGovernmentPage(state.items, second, false).items.map(item => item.id), [1, 2]);
  assert.throws(() => parseGovernmentPage({ items: [{ id: 1 }], total: 1, limit: 20, offset: 0 }));
});
