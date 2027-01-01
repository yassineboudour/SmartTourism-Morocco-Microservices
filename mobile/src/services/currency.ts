import type { Language } from './language.ts';

export type CurrencyCode = 'MAD' | 'EUR' | 'USD';
export const CURRENCIES: readonly CurrencyCode[] = ['MAD', 'EUR', 'USD'] as const;
export const FX_STORAGE_KEY = 'smarttourism:fx_rates_v1';
export const FX_ENDPOINT = 'https://api.frankfurter.dev/v1/latest?base=EUR&symbols=MAD,USD';
export const FX_CACHE_TTL_MS = 24 * 60 * 60 * 1000;
export const FX_TIMEOUT_MS = 3000;

export interface ExchangeRates {
  base: 'MAD';
  rates: Record<CurrencyCode, number>;
  fetchedAt: string;
  source: 'frankfurter_ecb' | 'fallback_indicative';
}

export interface FxStorageAdapter {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
}

export const FALLBACK_RATES: ExchangeRates = {
  base: 'MAD',
  rates: {
    MAD: 1,
    EUR: 0.092,
    USD: 0.10,
  },
  fetchedAt: 'static',
  source: 'fallback_indicative',
};

let storageOverride: FxStorageAdapter | null | undefined;
let cachedStoragePromise: Promise<FxStorageAdapter | null> | null = null;
let memoryRates: ExchangeRates | null = null;

async function resolveStorage(): Promise<FxStorageAdapter | null> {
  if (storageOverride !== undefined) return storageOverride;
  if (!cachedStoragePromise) {
    cachedStoragePromise = import('@react-native-async-storage/async-storage')
      .then(mod => {
        const candidate = (mod as { default?: FxStorageAdapter }).default ?? (mod as unknown as FxStorageAdapter);
        return candidate && typeof candidate.getItem === 'function' ? candidate : null;
      })
      .catch(() => null);
  }
  return cachedStoragePromise;
}

/** Testing helper: inject storage mock or reset in-memory FX cache. */
export function resetCurrencyForTests(adapter: FxStorageAdapter | null | undefined = undefined) {
  storageOverride = adapter;
  cachedStoragePromise = null;
  memoryRates = null;
}

function isValidRates(value: unknown): value is ExchangeRates {
  if (!value || typeof value !== 'object') return false;
  const candidate = value as Partial<ExchangeRates>;
  if (candidate.base !== 'MAD' || !candidate.rates || typeof candidate.rates !== 'object') return false;
  if (candidate.source !== 'frankfurter_ecb' && candidate.source !== 'fallback_indicative') return false;
  if (typeof candidate.fetchedAt !== 'string') return false;
  const { MAD, EUR, USD } = candidate.rates;
  return (
    MAD === 1 &&
    typeof EUR === 'number' && Number.isFinite(EUR) && EUR > 0 &&
    typeof USD === 'number' && Number.isFinite(USD) && USD > 0
  );
}

function isFresh(rates: ExchangeRates, nowMs: number): boolean {
  if (rates.source !== 'frankfurter_ecb') return false;
  const parsed = Date.parse(rates.fetchedAt);
  if (!Number.isFinite(parsed)) return false;
  return nowMs - parsed >= 0 && nowMs - parsed < FX_CACHE_TTL_MS;
}

export function parseFrankfurterPayload(payload: unknown, fetchedAt = new Date().toISOString()): ExchangeRates | null {
  if (!payload || typeof payload !== 'object') return null;
  const data = payload as { base?: unknown; rates?: Record<string, unknown> };
  if (data.base !== 'EUR' || !data.rates || typeof data.rates !== 'object') return null;
  const eurToMad = data.rates.MAD;
  const eurToUsd = data.rates.USD;
  if (
    typeof eurToMad !== 'number' || !Number.isFinite(eurToMad) || eurToMad <= 0 ||
    typeof eurToUsd !== 'number' || !Number.isFinite(eurToUsd) || eurToUsd <= 0
  ) {
    return null;
  }
  return {
    base: 'MAD',
    rates: {
      MAD: 1,
      EUR: Number((1 / eurToMad).toFixed(6)),
      USD: Number((eurToUsd / eurToMad).toFixed(6)),
    },
    fetchedAt,
    source: 'frankfurter_ecb',
  };
}

export async function getExchangeRates(options?: {
  fetcher?: typeof fetch;
  nowMs?: number;
  forceRefresh?: boolean;
}): Promise<ExchangeRates> {
  const nowMs = options?.nowMs ?? Date.now();
  if (!options?.forceRefresh && memoryRates && isFresh(memoryRates, nowMs)) {
    return memoryRates;
  }

  const storage = await resolveStorage();
  if (!options?.forceRefresh && storage) {
    try {
      const raw = await storage.getItem(FX_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (isValidRates(parsed) && isFresh(parsed, nowMs)) {
          memoryRates = parsed;
          return parsed;
        }
      }
    } catch {
      // Ignore corrupt cache and proceed to fetch.
    }
  }

  const fetcher = options?.fetcher ?? fetch;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FX_TIMEOUT_MS);
  try {
    const response = await fetcher(FX_ENDPOINT, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    const parsed = parseFrankfurterPayload(payload, new Date(nowMs).toISOString());
    if (!parsed) throw new Error('Invalid Frankfurter payload');
    memoryRates = parsed;
    if (storage) {
      await storage.setItem(FX_STORAGE_KEY, JSON.stringify(parsed)).catch(() => undefined);
    }
    return parsed;
  } catch {
    return FALLBACK_RATES;
  } finally {
    clearTimeout(timer);
  }
}

export function convertFromMad(
  amountMad: number,
  currency: CurrencyCode,
  rates: ExchangeRates = FALLBACK_RATES,
): number {
  if (!Number.isFinite(amountMad)) return 0;
  if (currency === 'MAD') return amountMad;
  const factor = rates.rates[currency];
  if (typeof factor !== 'number' || !Number.isFinite(factor) || factor <= 0) return amountMad;
  return amountMad * factor;
}

export function formatMoney(
  amountMad: number,
  currency: CurrencyCode,
  lang: Language,
  rates: ExchangeRates = FALLBACK_RATES,
): string {
  const converted = convertFromMad(amountMad, currency, rates);
  if (currency === 'MAD') {
    const unit = lang === 'ar' ? 'درهم' : 'MAD';
    return `${Math.round(converted).toLocaleString(lang)} ${unit}`;
  }
  const symbol = currency === 'EUR' ? '€' : '$';
  const rounded = converted.toLocaleString(lang, {
    minimumFractionDigits: Math.abs(converted) < 10 ? 2 : 0,
    maximumFractionDigits: Math.abs(converted) < 10 ? 2 : 0,
  });
  return currency === 'EUR' ? `${rounded} ${symbol}` : `${symbol}${rounded}`;
}
