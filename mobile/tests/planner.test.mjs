import assert from 'node:assert/strict';
import test from 'node:test';
import { parseTrip, plannerBody } from '../src/services/planner.ts';

const plan = { plan_id: null, request: { destination: 'Marrakech' }, days: [{ day: 1, visits: [{ place_id: 1,
  name: 'Musée', latitude: 31.6, longitude: -8 }], straight_line_distance_km: 0, visit_minutes: 90, notes: [] }],
  budget: {}, warnings: [], alternatives: [], methodology: {} };
test('planner validates a usable plan', () => assert.equal(parseTrip(plan).days[0].visits[0].name, 'Musée'));
test('planner rejects malformed API responses', () => assert.throws(() => parseTrip({ days: 'bad' })));
test('planner serializes structured input only', () => assert.match(plannerBody({ destination: 'Rabat' }), /"destination":"Rabat"/));
