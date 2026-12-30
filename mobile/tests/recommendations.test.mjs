import assert from 'node:assert/strict';
import test from 'node:test';
import { parseRecommendations, recommendationBody } from '../src/services/recommendations.ts';
test('recommendation request supports city cold start and optional consented GPS', () => {
  const city = JSON.parse(recommendationBody({ city: 'Marrakech', categories: [], radius_km: 50, limit: 8, diversity: true }));
  assert.equal(city.city, 'Marrakech'); assert.deepEqual(city.categories, []);
  const gps = JSON.parse(recommendationBody({ categories: ['Musée'], latitude: 31.6, longitude: -8,
    radius_km: 20, limit: 8, diversity: true }));
  assert.equal(gps.latitude, 31.6); assert.equal('city' in gps, false);
});
test('recommendation response keeps factual explanation and place navigation id', () => {
  const item = { place_id: 70, name: 'Bahia', category: 'Palais', rank: 1, score: .7, distance_km: 1.2,
    latitude: 31.6, longitude: -8, city: 'Marrakech', explanation: 'Catégorie du catalogue.' };
  assert.equal(parseRecommendations({ items: [item], limitations: [], reference: 'user_coordinates' }).items[0].place_id, 70);
  assert.throws(() => parseRecommendations({ items: [{ name: 'fake' }], limitations: [], reference: 'user_coordinates' }));
});
