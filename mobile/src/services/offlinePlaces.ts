import AsyncStorage from '@react-native-async-storage/async-storage';
import type { PlaceDetail } from '../types/api';
import { api } from './api';
import { ApiError } from './http';

type Entry = { place: PlaceDetail; cachedAt: string };
type Store = { favorites: Entry[]; recent: Entry[] };
const key = 'smarttourism.public-places.v1';
let pending = Promise.resolve();

async function read(): Promise<Store> {
  const raw = await AsyncStorage.getItem(key);
  if (!raw) return { favorites: [], recent: [] };
  try {
    const value = JSON.parse(raw) as Store;
    return value && Array.isArray(value.favorites) && Array.isArray(value.recent)
      ? value
      : { favorites: [], recent: [] };
  } catch {
    return { favorites: [], recent: [] };
  }
}

function update(change: (store: Store) => Store) {
  const result = pending.then(async () => AsyncStorage.setItem(key, JSON.stringify(change(await read()))));
  pending = result.catch(() => undefined);
  return result;
}

export async function favorites() {
  await pending;
  return (await read()).favorites;
}

export async function toggleFavorite(place: PlaceDetail) {
  await update(store => {
    const existing = store.favorites.some(entry => entry.place.place_id === place.place_id);
    if (!existing && store.favorites.length >= 100) throw new Error('favorites_limit');
    return { ...store, favorites: existing ? store.favorites.filter(entry => entry.place.place_id !== place.place_id) :
      [{ place, cachedAt: new Date().toISOString() }, ...store.favorites] };
  });
  return (await favorites()).some(entry => entry.place.place_id === place.place_id);
}

export async function loadPublicPlace(id: number, signal: AbortSignal) {
  try {
    const place = await api.place(id, signal);
    const entry = { place, cachedAt: new Date().toISOString() };
    await update(store => ({
      favorites: store.favorites.map(item => item.place.place_id === id ? entry : item),
      recent: [entry, ...store.recent.filter(item => item.place.place_id !== id)].slice(0, 20),
    })).catch(() => undefined);
    return { place, cachedAt: null };
  } catch (error) {
    if (signal.aborted || !(error instanceof ApiError) || !['network', 'timeout'].includes(error.kind)) throw error;
    const store = await read().catch(() => ({ favorites: [], recent: [] }));
    const cached = [...store.recent, ...store.favorites].find(item => item.place.place_id === id);
    if (!cached) throw error;
    return cached;
  }
}
