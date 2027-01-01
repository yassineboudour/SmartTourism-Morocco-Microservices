import assert from 'node:assert/strict';
import test from 'node:test';
import { parseTrip, plannerBody } from '../src/services/planner.ts';

const plan = { plan_id: null, request: { destination: 'Marrakech' }, days: [{ day: 1, visits: [{ place_id: 1,
  name: 'Musée', latitude: 31.6, longitude: -8 }], straight_line_distance_km: 0, visit_minutes: 90, notes: [] }],
  budget: {}, warnings: [], alternatives: [], methodology: {} };
test('planner validates a usable plan', () => assert.equal(parseTrip(plan).days[0].visits[0].name, 'Musée'));
test('planner validates enriched inter-city route plans', () => {
  const intercity = {
    ...plan,
    request: { ...plan.request, origin: 'Casablanca', destination: 'Rabat' },
    route_summary: { origin: 'Casablanca', destination: 'Rabat', corridor_distance_km: 84.7, en_route_stops: 1, destination_stops: 1 },
    days: [{ day: 1, theme: 'Trajet Casablanca → Rabat', visits: [{ place_id: 771, name: 'Plage Des Sablettes', category: 'Plage',
      latitude: 33.7, longitude: -7.4, visit_minutes: 90, segment: 'en_route', time_slot: 'morning', detour_km: 0.0, highlights: [] }],
      straight_line_distance_km: 0, visit_minutes: 90, notes: [] }],
    en_route_alternatives: [],
  };
  const parsed = parseTrip(intercity);
  assert.equal(parsed.route_summary?.origin, 'Casablanca');
  assert.equal(parsed.days[0].visits[0].segment, 'en_route');
  assert.equal(parsed.days[0].visits[0].time_slot, 'morning');
});
test('planner rejects malformed API responses', () => assert.throws(() => parseTrip({ days: 'bad' })));
test('planner serializes structured input only', () => assert.match(plannerBody({ destination: 'Rabat' }), /"destination":"Rabat"/));
