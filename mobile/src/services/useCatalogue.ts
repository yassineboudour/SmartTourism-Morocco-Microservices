import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';
import { mergePage } from './catalogue';
import type { PlaceQuery } from './discovery';
import type { PlaceSummary } from '../types/api';

const empty = { items: [] as PlaceSummary[], total: 0, next: 0, hasMore: false };

export function useCatalogue({ q, category, city, limit }: PlaceQuery) {
  const [page, setPage] = useState(empty);
  const [busy, setBusy] = useState<'initial' | 'more' | 'refresh' | null>('initial');
  const [error, setError] = useState<typeof busy>(null);
  const active = useRef<AbortController | null>(null);

  const load = useCallback(async (mode: NonNullable<typeof busy>, offset: number) => {
    if (mode !== 'initial' && active.current) return;
    active.current?.abort();
    const request = new AbortController();
    active.current = request;
    setBusy(mode);
    setError(null);
    if (mode === 'initial') setPage(empty);
    try {
      const data = await api.places(request.signal, { q, category, city, limit, offset });
      if (!request.signal.aborted) setPage(previous => mergePage(previous.items, data, mode !== 'more'));
    } catch {
      if (!request.signal.aborted) setError(mode);
    } finally {
      if (active.current === request) {
        active.current = null;
        if (!request.signal.aborted) setBusy(null);
      }
    }
  }, [q, category, city, limit]);

  useEffect(() => {
    void load('initial', 0);
    return () => { active.current?.abort(); active.current = null; };
  }, [load]);

  return { ...page, busy, error, refresh: () => void load('refresh', 0),
    more: () => { if (page.hasMore) void load('more', page.next); } };
}
