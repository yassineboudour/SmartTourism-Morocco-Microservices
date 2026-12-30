import { cities } from './discovery.ts';

function fold(value: string) {
  return value.trim().toLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
}

export function pageOf(options: readonly string[], query: string, page: number, aliases = true,
                       catalogue: Record<string, readonly string[]> = {}) {
  const term = fold(query);
  const names = new Map<string, string[]>();
  if (aliases && term) {
    for (const group of cities) {
      const keys = group.map(fold);
      for (const key of keys) names.set(key, keys);
    }
  }
  const ranked = options.map(value => {
    const key = fold(value);
    const local = names.get(key) ?? [key];
    const keys = term && Object.hasOwn(catalogue, value) ? [...local, ...catalogue[value]!.map(fold)] : local;
    const rank = !term || keys.includes(term) ? 0 : keys.some(k => k.startsWith(term)) ? 1 :
      keys.some(k => k.includes(term)) ? 2 : 3;
    return { value, rank };
  }).filter(item => item.rank < 3).sort((a, b) => a.rank - b.rank);
  // A refreshed filter list may be shorter than the currently visible page.
  const lastPage = Math.max(0, Math.ceil(ranked.length / 6) - 1);
  const start = Math.min(Math.max(0, page), lastPage) * 6;
  return { items: ranked.slice(start, start + 6).map(item => item.value), remaining: Math.max(0, ranked.length - start - 6) };
}
