export const cities = [
  ['Marrakech', 'marrakesh', 'مراكش'],
  ['Rabat', 'الرباط'],
  ['Casablanca', 'الدار البيضاء'],
  ['Fès', 'fes', 'fez', 'فاس'],
  ['Tanger', 'tangier', 'طنجة'],
  ['Agadir', 'اكادير', 'أكادير'],
  ['Meknès', 'meknes', 'مكناس'],
  ['Chefchaouen', 'شفشاون'],
  ['Essaouira', 'الصويرة'],
  ['Ouarzazate', 'ورزازات'],
] as const;

export const categories = [
  { value: 'Monument historique', label: 'Monuments', icon: 'business-outline', tint: '#EFD9C7' },
  { value: 'Musée', label: 'Musées', icon: 'color-palette-outline', tint: '#E7E8D1' },
  { value: 'Jardin', label: 'Jardins', icon: 'leaf-outline', tint: '#DBE8DB' },
  { value: 'Montagne', label: 'Montagnes', icon: 'triangle-outline', tint: '#E0E7E9' },
] as const;

export const quickLinks = [
  { path: '/trip', label: 'Mon voyage IA', icon: 'calendar-outline' },
  { path: '/travel', label: 'Infos officielles', icon: 'information-circle-outline' },
  { path: '/explore', label: 'Explorer', icon: 'compass-outline' },
  { path: '/map', label: 'Carte', icon: 'map-outline' },
  { path: '/recommendations', label: 'Suggestions', icon: 'bookmark-outline' },
  { path: '/assistant', label: 'Assistant IA', icon: 'sparkles-outline' },
] as const;

export function searchParams(value: string): { q: string } | { city: string } | null {
  const q = value.trim().slice(0, 100);
  if (!q) return null;
  const city = cities.find(group => group.some(alias => alias.toLowerCase() === q.toLowerCase()));
  return city ? { city: city[0] } : { q };
}

export type PlaceQuery = { q?: string; category?: string; city?: string; limit?: number; offset?: number };

export function placesPath(filters: PlaceQuery) {
  const values = new URLSearchParams({ limit: String(filters.limit ?? 8) });
  if (filters.offset !== undefined) values.set('offset', String(filters.offset));
  for (const key of ['q', 'category', 'city'] as const) {
    if (filters[key]) values.set(key, filters[key]);
  }
  return '/api/v1/places?' + values.toString();
}

export function greeting(name?: string) {
  return name?.trim() ? `Bonjour, ${name.trim()}` : 'Bienvenue';
}

export function placeHref(placeId: number) {
  return { pathname: '/places/[id]' as const, params: { id: String(placeId) } };
}

export function teaser(description: string) {
  const clean = description.replace(/\s+/g, ' ').trim();
  if (clean.length <= 130) return clean;
  return clean.slice(0, 130).replace(/\s+\S*$/, '') + '…';
}
