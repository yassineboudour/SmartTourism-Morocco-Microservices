import type { GovernmentPage, GovernmentRecord } from '../types/api';

export const travelKinds = ['hotels', 'agencies', 'guides', 'statistics'] as const;
export type TravelKind = typeof travelKinds[number];

export function isTravelKind(value: unknown): value is TravelKind {
  return typeof value === 'string' && travelKinds.includes(value as TravelKind);
}

export function travelPath(kind: TravelKind, filters: Record<string, string | number | undefined> = {}) {
  const values = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined && value !== '') values.set(key, String(value));
  });
  const suffix = values.size ? `?${values}` : '';
  return `/api/v1/travel/${kind}${suffix}`;
}

export function parseGovernmentPage(value: unknown): GovernmentPage {
  const page = value as Partial<GovernmentPage> | null;
  if (!page || !Array.isArray(page.items) || !Number.isSafeInteger(page.total) ||
      !Number.isSafeInteger(page.limit) || !Number.isSafeInteger(page.offset) ||
      page.items.some(item => !validRecord(item))) throw new Error('Invalid government payload');
  return page as GovernmentPage;
}

function validRecord(value: unknown): value is GovernmentRecord {
  const item = value as Partial<GovernmentRecord> | null;
  return Boolean(item && Number.isSafeInteger(item.id) && item.historical === true &&
    typeof item.source_file === 'string' && typeof item.freshness_note === 'string');
}

export const travelSections = [
  { kind: 'hotels', title: 'Hébergements', copy: 'Annuaire officiel des hébergements classés en 2010.', icon: 'bed-outline' },
  { kind: 'agencies', title: 'Agences de voyages', copy: 'Coordonnées et agréments issus de l’annuaire historique.', icon: 'briefcase-outline' },
  { kind: 'guides', title: 'Guides touristiques', copy: 'Professionnels recensés dans l’annuaire officiel historique.', icon: 'people-outline' },
  { kind: 'statistics', title: 'Informations touristiques', copy: 'Indicateurs officiels historiques, avec leur période.', icon: 'stats-chart-outline' },
] as const;

export function mergeGovernmentPage(previous: GovernmentRecord[], page: GovernmentPage, reset: boolean) {
  const items = reset ? page.items : [...previous, ...page.items.filter(next => !previous.some(row => row.id === next.id))];
  return { items, total: page.total, next: page.offset + page.items.length,
    hasMore: page.offset + page.items.length < page.total };
}
