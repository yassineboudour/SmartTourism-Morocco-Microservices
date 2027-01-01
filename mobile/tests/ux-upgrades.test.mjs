import assert from 'node:assert/strict';
import test from 'node:test';
import {
  convertFromMad,
  FALLBACK_RATES,
  formatMoney,
  FX_STORAGE_KEY,
  getExchangeRates,
  parseFrankfurterPayload,
  resetCurrencyForTests,
} from '../src/services/currency.ts';
import {
  activeTrip,
  clearActiveTrip,
  hydrateActiveTrip,
  setActiveTrip,
  setTripStorageForTests,
  STORAGE_KEY,
} from '../src/services/tripSession.ts';
import { translate } from '../src/services/language.ts';

function memoryStorage() {
  const map = new Map();
  return {
    map,
    async getItem(key) { return map.has(key) ? map.get(key) : null; },
    async setItem(key, value) { map.set(key, String(value)); },
    async removeItem(key) { map.delete(key); },
  };
}

const samplePlan = {
  plan_id: 'plan-offline-1',
  request: {
    destination: 'Marrakech',
    days: 2,
    travelers: 2,
    interests: ['Musée'],
    pace: 'balanced',
    mobility: 'standard',
    transport: 'unknown',
    available_hours_per_day: 8,
    include_place_ids: [],
    avoid_place_ids: [],
    budget: {
      budget: 2000,
      scope: 'total',
      currency: 'MAD',
      travelers: 2,
      days: 2,
      comfort: 'standard',
      prefer_free: false,
      costs: [],
    },
  },
  days: [
    {
      day: 1,
      straight_line_distance_km: 3.4,
      visit_minutes: 120,
      notes: [],
      weather: {
        date: '2026-05-01',
        condition: 'clear',
        label_fr: 'Ensoleillé',
        temp_min_c: 16,
        temp_max_c: 29,
        precipitation_probability_pct: 5,
        source: 'open-meteo',
      },
      visits: [
        {
          place_id: 101,
          name: 'Palais Bahia',
          category: 'Monument historique',
          latitude: 31.6216,
          longitude: -7.9817,
          city: 'Marrakech',
          visit_minutes: 90,
          from_previous: {
            distance_km: 2.1,
            distance_kind: 'road',
            duration_minutes: 9,
            duration_note: 'OSRM',
          },
        },
      ],
    },
  ],
  budget: {
    available_total: 2000,
    known_total: 0,
    payable_total: 0,
    remaining_known: 2000,
    status: 'indeterminate',
    unknown_categories: ['accommodation'],
    warnings: [],
  },
  alternatives: [],
  route_geometry: [[31.6216, -7.9817], [31.6295, -7.9811]],
  warnings: [],
  methodology: {},
};

test('parseFrankfurterPayload computes MAD->EUR and MAD->USD rates accurately', () => {
  const parsed = parseFrankfurterPayload(
    { base: 'EUR', date: '2026-05-01', rates: { MAD: 10.8, USD: 1.12 } },
    '2026-05-01T10:00:00.000Z',
  );
  assert.ok(parsed);
  assert.equal(parsed.base, 'MAD');
  assert.equal(parsed.source, 'frankfurter_ecb');
  assert.equal(parsed.rates.MAD, 1);
  assert.ok(Math.abs(parsed.rates.EUR - 1 / 10.8) < 1e-5);
  assert.ok(Math.abs(parsed.rates.USD - 1.12 / 10.8) < 1e-5);
  assert.equal(parseFrankfurterPayload({ base: 'USD', rates: { MAD: 10 } }), null);
});

test('currency conversion and formatting handle MAD, EUR, USD and fallback honestly', () => {
  const rates = {
    base: 'MAD',
    rates: { MAD: 1, EUR: 0.092, USD: 0.1 },
    fetchedAt: '2026-05-01T00:00:00.000Z',
    source: 'fallback_indicative',
  };
  assert.equal(convertFromMad(1000, 'MAD', rates), 1000);
  assert.equal(convertFromMad(1000, 'EUR', rates), 92);
  assert.equal(convertFromMad(1000, 'USD', rates), 100);
  assert.match(formatMoney(1000, 'MAD', 'fr', rates), /MAD/);
  assert.match(formatMoney(1000, 'MAD', 'ar', rates), /درهم/);
  assert.match(formatMoney(1000, 'EUR', 'fr', rates), /€/);
  assert.match(formatMoney(1000, 'USD', 'en', rates), /^\$100$/);
  assert.equal(FALLBACK_RATES.source, 'fallback_indicative');
});

test('getExchangeRates caches Frankfurter payload for 24h and falls back on network failure', async () => {
  const store = memoryStorage();
  resetCurrencyForTests(store);
  let calls = 0;
  const fetcher = async () => {
    calls++;
    return {
      ok: true,
      status: 200,
      json: async () => ({ base: 'EUR', rates: { MAD: 10.5, USD: 1.05 } }),
    };
  };
  const now = Date.parse('2026-05-01T12:00:00.000Z');
  const first = await getExchangeRates({ fetcher, nowMs: now });
  assert.equal(first.source, 'frankfurter_ecb');
  assert.equal(calls, 1);
  assert.ok(store.map.has(FX_STORAGE_KEY));

  // Second call within 24h uses cache
  const second = await getExchangeRates({ fetcher, nowMs: now + 60_000 });
  assert.equal(second.source, 'frankfurter_ecb');
  assert.equal(calls, 1);

  // Force refresh with failing network returns honest fallback
  const fallback = await getExchangeRates({
    fetcher: async () => { throw new Error('offline'); },
    nowMs: now + 120_000,
    forceRefresh: true,
  });
  assert.equal(fallback.source, 'fallback_indicative');
  assert.deepEqual(fallback.rates, FALLBACK_RATES.rates);

  resetCurrencyForTests(undefined);
});

test('tripSession persists, hydrates, and clears TripPlan safely with and without storage', async () => {
  const store = memoryStorage();
  setTripStorageForTests(store);
  await clearActiveTrip();
  assert.equal(activeTrip(), null);

  setActiveTrip(samplePlan);
  // Allow background write microtask to finish
  await new Promise(resolve => setTimeout(resolve, 10));
  assert.ok(store.map.has(STORAGE_KEY));

  // Simulate app cold start: wipe memory while keeping storage
  setTripStorageForTests(store);
  await clearActiveTrip();
  await store.setItem(STORAGE_KEY, JSON.stringify(samplePlan));
  assert.equal(activeTrip(), null);

  const restored = await hydrateActiveTrip();
  assert.ok(restored);
  assert.equal(restored.plan_id, 'plan-offline-1');
  assert.equal(restored.days[0].weather?.condition, 'clear');
  assert.equal(restored.days[0].visits[0].from_previous?.distance_kind, 'road');
  assert.equal(restored.route_geometry?.length, 2);

  // Corrupt JSON does not throw
  await clearActiveTrip();
  await store.setItem(STORAGE_KEY, '{bad-json');
  assert.equal(await hydrateActiveTrip(), null);

  // Null storage adapter (Node fallback) never throws
  setTripStorageForTests(null);
  await clearActiveTrip();
  setActiveTrip(samplePlan);
  assert.equal(activeTrip()?.plan_id, 'plan-offline-1');
  await clearActiveTrip();
  assert.equal(await hydrateActiveTrip(), null);

  setTripStorageForTests(undefined);
});

test('all new UX upgrade translation keys resolve in FR, EN, and AR', () => {
  const keys = [
    'offlineCachedTrip',
    'indicativeRateNote',
    'indicativeRateFallback',
    'roadRoute',
    'roadDistanceUnit',
    'estimatedTravelMin',
    'weatherForecast',
    'precipitationChance',
    'currencyLabel',
    'weatherClear',
    'weatherPartlyCloudy',
    'weatherCloudy',
    'weatherFog',
    'weatherRain',
    'weatherStorm',
    'weatherSnow',
    'savedTripsSection',
    'timelineStart',
    'clearCache',
  ];
  for (const key of keys) {
    for (const lang of ['fr', 'en', 'ar']) {
      const value = translate(lang, key, 18);
      assert.notEqual(value, key, `Missing ${lang} translation for ${key}`);
      assert.ok(value.trim().length > 0, `Empty ${lang} translation for ${key}`);
    }
  }
});
