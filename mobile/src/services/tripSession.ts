import type { TripPlan } from '../types/api.ts';
import { parseTrip } from './planner.ts';

export const STORAGE_KEY = 'smarttourism:active_trip_v1';

export interface TripStorageAdapter {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem(key: string): Promise<void>;
}

let active: TripPlan | null = null;
let storageOverride: TripStorageAdapter | null | undefined;
let cachedStoragePromise: Promise<TripStorageAdapter | null> | null = null;

async function resolveStorage(): Promise<TripStorageAdapter | null> {
  if (storageOverride !== undefined) return storageOverride;
  if (!cachedStoragePromise) {
    cachedStoragePromise = import('@react-native-async-storage/async-storage')
      .then(mod => {
        const candidate = (mod as { default?: TripStorageAdapter }).default ?? (mod as unknown as TripStorageAdapter);
        return candidate && typeof candidate.getItem === 'function' ? candidate : null;
      })
      .catch(() => null);
  }
  return cachedStoragePromise;
}

/** Testing helper: inject a mock storage adapter or null to simulate unavailable storage. */
export function setTripStorageForTests(adapter: TripStorageAdapter | null | undefined) {
  storageOverride = adapter;
  cachedStoragePromise = null;
}

export function activeTrip(): TripPlan | null {
  return active;
}

export function setActiveTrip(plan: TripPlan | null): void {
  active = plan;
  void resolveStorage()
    .then(storage => {
      if (!storage) return;
      if (plan === null) {
        return storage.removeItem(STORAGE_KEY);
      }
      return storage.setItem(STORAGE_KEY, JSON.stringify(plan));
    })
    .catch(() => undefined);
}

export async function hydrateActiveTrip(): Promise<TripPlan | null> {
  if (active) return active;
  try {
    const storage = await resolveStorage();
    if (!storage) return null;
    const raw = await storage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = parseTrip(JSON.parse(raw));
    active = parsed;
    return parsed;
  } catch {
    return null;
  }
}

export async function clearActiveTrip(): Promise<void> {
  active = null;
  try {
    const storage = await resolveStorage();
    if (storage) await storage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage errors when clearing cache.
  }
}
