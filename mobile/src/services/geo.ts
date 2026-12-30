import { mapPoint } from './catalogue.ts';

export type Point = { latitude: number; longitude: number };
export type Region = Point & { latitudeDelta: number; longitudeDelta: number };

export const morocco: Region = { latitude: 30.5, longitude: -8, latitudeDelta: 15, longitudeDelta: 14 };
export const markerLimit = 60;

export function viewport(region: Region) {
  const { latitude, longitude, latitudeDelta, longitudeDelta } = region;
  const south = Math.max(-90, latitude - latitudeDelta / 2);
  const north = Math.min(90, latitude + latitudeDelta / 2);
  const west = longitude - longitudeDelta / 2;
  const east = longitude + longitudeDelta / 2;
  return latitudeDelta > 0 && latitudeDelta <= 35 && longitudeDelta > 0 && longitudeDelta <= 40 &&
    south < north && west >= -180 && east <= 180 ? { south, west, north, east } : null;
}

export function markersPath(bounds: NonNullable<ReturnType<typeof viewport>>, category: string) {
  const query = new URLSearchParams({ limit: String(markerLimit) });
  Object.entries(bounds).forEach(([key, value]) => query.set(key, String(value)));
  if (category) query.set('category', category);
  return '/api/v1/places/map?' + query.toString();
}

export function nearbyPath(point: Point, radius: number) {
  return '/api/v1/places/nearby?' + new URLSearchParams({
    latitude: String(point.latitude), longitude: String(point.longitude), radius_km: String(radius), limit: '20',
  }).toString();
}

export async function locate(provider: {
  requestForegroundPermissionsAsync(): Promise<{ granted: boolean }>;
  getCurrentPositionAsync(): Promise<{ coords: Point & { accuracy: number | null } }>;
}) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    if (!(await provider.requestForegroundPermissionsAsync()).granted) return { status: 'denied' } as const;
    const { coords } = await Promise.race([
      provider.getCurrentPositionAsync(),
      new Promise<never>((_, reject) => { timer = setTimeout(reject, 15000); }),
    ]);
    const point = mapPoint(coords.latitude, coords.longitude);
    return point ? { status: 'found', point, accuracy: coords.accuracy } as const
      : { status: 'unavailable' } as const;
  } catch {
    return { status: 'unavailable' } as const;
  } finally {
    clearTimeout(timer);
  }
}

export function mapHref(placeId: number) {
  return { pathname: '/map', params: { placeId: String(placeId) } } as const;
}

export function scheduleMarkers<T>(request: (signal: AbortSignal) => Promise<T>,
  success: (result: T) => void, failure: () => void, delay = 350) {
  const controller = new AbortController();
  const timer = setTimeout(() => {
    void request(controller.signal).then(data => {
      if (!controller.signal.aborted) success(data);
    }).catch(() => {
      if (!controller.signal.aborted) failure();
    });
  }, delay);
  return () => { clearTimeout(timer); controller.abort(); };
}

export type MapSize = { width: number; height: number };

export function settleRegion(current: Region, next: Region, { width, height }: MapSize) {
  if (!mapPoint(next.latitude, next.longitude) || !Number.isFinite(next.latitudeDelta) ||
      !Number.isFinite(next.longitudeDelta) || next.latitudeDelta <= 0 || next.longitudeDelta <= 0) return current;
  // Ignore movements and span corrections smaller than two screen points.
  const latTolerance = height > 0 ? 2 * current.latitudeDelta / height : 0.00001;
  const lonTolerance = width > 0 ? 2 * current.longitudeDelta / width : 0.00001;
  return Math.abs(next.latitude - current.latitude) <= latTolerance &&
    Math.abs(next.longitude - current.longitude) <= lonTolerance &&
    Math.abs(next.latitudeDelta - current.latitudeDelta) <= latTolerance &&
    Math.abs(next.longitudeDelta - current.longitudeDelta) <= lonTolerance &&
    Boolean(viewport(current)) === Boolean(viewport(next)) ? current : next;
}
