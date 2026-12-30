import { searchParams } from './discovery.ts';
import type { PlacePage, PlaceSummary } from '../types/api.ts';

export const PAGE_SIZE = 20;
export const SEARCH_DELAY = 350;

export function catalogueQuery(text: string, category: string, city: string) {
  const search = searchParams(text);
  return {
    q: search && 'q' in search ? search.q : (city && search && 'city' in search && search.city !== city ? text.trim() : ''),
    category,
    city: city || (search && 'city' in search ? search.city : ''),
    limit: PAGE_SIZE,
  };
}

export function mergePage(items: PlaceSummary[], page: PlacePage, reset: boolean) {
  const merged = new Map((reset ? [] : items).map(place => [place.place_id, place]));
  for (const place of page.items) merged.set(place.place_id, place);
  const next = page.offset + page.items.length;
  return { items: [...merged.values()], total: page.total, next,
    hasMore: page.items.length > 0 && next < page.total };
}

export function placeId(value: unknown) {
  if (typeof value !== 'string' || !/^[1-9]\d*$/.test(value)) return null;
  const id = Number(value);
  return Number.isSafeInteger(id) ? id : null;
}

export function mapPoint(latitude: number | null, longitude: number | null) {
  return typeof latitude === 'number' && typeof longitude === 'number' &&
    Number.isFinite(latitude) && Number.isFinite(longitude) &&
    Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180
    ? { latitude, longitude } : null;
}

export function descriptionText(description: string | null | undefined) {
  return description?.trim() || 'Aucune description disponible pour ce lieu.';
}

export function mapLink(point: { latitude: number; longitude: number }) {
  return 'https://www.google.com/maps/search/?api=1&query=' +
    encodeURIComponent(`${point.latitude},${point.longitude}`);
}
