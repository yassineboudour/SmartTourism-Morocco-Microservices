import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { locate, mapHref, markersPath, morocco, nearbyPath, scheduleMarkers, settleRegion, viewport } from '../src/services/geo.ts';
import { groupMarkers } from '../src/services/mapClusters.ts';
import { placeHref } from '../src/services/discovery.ts';

test('initial viewport covers Marrakech and requests a bounded set of markers', () => {
  const bounds = viewport(morocco);
  assert.ok(bounds.south < 31.6 && bounds.north > 31.6 && bounds.west < -7.98 && bounds.east > -7.98);
  const url = new URL(markersPath(bounds, 'Musée & patrimoine'), 'https://example.test');
  assert.equal(url.pathname, '/api/v1/places/map');
  assert.equal(url.searchParams.get('category'), 'Musée & patrimoine');
  assert.equal(url.searchParams.get('limit'), '60');
  assert.equal(url.searchParams.get('south'), String(bounds.south));
  assert.ok(!markersPath(bounds, '').includes('category'));
});

test('invalid and oversized native viewports are skipped', () => {
  for (const overrides of [{ latitudeDelta: 36 }, { longitudeDelta: 41 }, { longitude: 180 },
    { latitudeDelta: 0 }, { latitude: NaN }]) assert.equal(viewport({ ...morocco, ...overrides }), null);
});

test('GPS permission accepted, then nearby uses actual GPS and selected radius', async () => {
  const point = { latitude: 31.6, longitude: -7.98 };
  const result = await locate({ requestForegroundPermissionsAsync: async () => ({ granted: true }),
    getCurrentPositionAsync: async () => ({ coords: { ...point, accuracy: 30 } }) });
  assert.deepEqual(result, { status: 'found', point, accuracy: 30 });
  assert.equal(nearbyPath(result.point, 15),
    '/api/v1/places/nearby?latitude=31.6&longitude=-7.98&radius_km=15&limit=20');
});

test('GPS denied never reads position and unavailable GPS is reported', async () => {
  const provider = { requestForegroundPermissionsAsync: async () => ({ granted: false }),
    getCurrentPositionAsync: async () => assert.fail('Denied GPS must not be read') };
  assert.deepEqual(await locate(provider), { status: 'denied' });
  assert.deepEqual(await locate({ ...provider, requestForegroundPermissionsAsync: async () => ({ granted: true }),
    getCurrentPositionAsync: async () => { throw new Error(); } }), { status: 'unavailable' });
});

test('viewport debounce cancels timers and in-flight fetches, ignoring late responses', async () => {
  scheduleMarkers(() => assert.fail('Cancelled timer fired'), assert.fail, assert.fail)();
  let complete;
  let reject;
  const started = new Promise(resolve => {
    const cancel = scheduleMarkers(signal => new Promise((resolveRequest, rejectRequest) => {
      complete = resolveRequest;
      reject = rejectRequest;
      resolve({ signal, cancel });
    }), assert.fail, assert.fail, 0);
  });
  const { signal, cancel } = await started;
  cancel();
  assert.ok(signal.aborted);
  complete([]);
  reject(new Error());
  await new Promise(resolve => setImmediate(resolve));
});

test('map request delivers markers, empty responses and network errors', async () => {
  for (const expected of [[{ place_id: 70 }], []]) {
    const result = await new Promise((resolve, reject) => scheduleMarkers(async () => expected, resolve, reject, 0));
    assert.deepEqual(result, expected);
  }
  await new Promise(resolve => scheduleMarkers(async () => { throw new Error(); }, assert.fail, resolve, 0));
});

test('map and details use the selected identifier in both directions', () => {
  assert.deepEqual(mapHref(70), { pathname: '/map', params: { placeId: '70' } });
  assert.deepEqual(placeHref(70), { pathname: '/places/[id]', params: { id: '70' } });
  const screen = readFileSync(new URL('../app/(tabs)/map.tsx', import.meta.url), 'utf8');
  const detail = readFileSync(new URL('../app/places/[id].tsx', import.meta.url), 'utf8');
  assert.match(screen, /initialRegion=\{initialRegion.current\}/);
  assert.match(screen, /onPress=\{\(\) => select\(marker.place\)\}/);
  assert.match(screen, /router\.push\(placeHref\(selection\.place_id\)\)/);
  assert.match(detail, /router\.navigate\(mapHref\(place\.place_id\)\)/);
});

test('MapKit subpixel region corrections keep the same request region', () => {
  const size = { width: 390, height: 600 };
  let region = morocco;
  for (let step = 0; step < 12; step++) {
    const offset = step % 2 === 0 ? 0.009 : -0.009;
    region = settleRegion(region, { ...morocco, latitude: morocco.latitude + offset,
      longitudeDelta: morocco.longitudeDelta + offset }, size);
    assert.strictEqual(region, morocco);
  }
  const dragged = { ...morocco, longitude: -7 };
  assert.strictEqual(settleRegion(region, dragged, size), dragged);
  const zoomed = { ...dragged, longitudeDelta: 8 };
  assert.strictEqual(settleRegion(dragged, zoomed, size), zoomed);
  assert.strictEqual(settleRegion(zoomed, { ...zoomed, longitudeDelta: Infinity }, size), zoomed);
});

test('loading and previews are outside native map layout and zoom controls keep their identity', () => {
  const screen = readFileSync(new URL('../app/(tabs)/map.tsx', import.meta.url), 'utf8');
  assert.match(screen, /footer: \{ position: 'absolute'/);
  assert.match(screen, /<View style=\{styles.footer\} pointerEvents="box-none">/);
  assert.match(screen, /const ZoomControls = memo\(/);
  assert.match(screen, /<MapView key=\{mapAttempt\}.*initialRegion=\{initialRegion.current\}/);
  assert.match(screen, /places: current.search === search \? current.places : noPlaces/);
});

test('cluster keys are stable, zoom separates nearby places, and selected pins stay visible', () => {
  const region = { latitude: 31.6, longitude: -8, latitudeDelta: 10, longitudeDelta: 10 };
  const size = { width: 400, height: 600 };
  const first = { place_id: 1, latitude: 31.6, longitude: -8 };
  const second = { place_id: 2, latitude: 31.6, longitude: -7.95 };
  const distant = { place_id: 3, latitude: 31.6, longitude: -5 };
  const places = [first, second, distant];
  const markers = groupMarkers(places, region, size);
  assert.deepEqual(groupMarkers([...places].reverse(), region, size), markers);
  const cluster = markers.find(marker => marker.kind === 'cluster');
  assert.equal(cluster.key, 'group-1-2');
  assert.deepEqual(cluster.places, [first, second]);
  assert.equal(cluster.point.latitude, first.latitude);
  assert.ok(cluster.point.longitude > first.longitude && cluster.point.longitude < second.longitude);
  assert.equal(groupMarkers(places, { ...region, longitudeDelta: 0.1, latitudeDelta: 0.1 }, size)
    .filter(marker => marker.kind === 'pin').length, 3);
  assert.ok(groupMarkers(places, region, size, 1).some(marker => marker.kind === 'pin' && marker.place === first));
  assert.equal(groupMarkers([first, { ...first, place_id: 2, name: 'Même position' }],
    { ...region, longitudeDelta: 0.002, latitudeDelta: 0.002 }, size)[0].places.length, 2);
});
