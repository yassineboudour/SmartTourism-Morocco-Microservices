export class ApiError extends Error {
  readonly kind: 'config' | 'network' | 'timeout' | 'http' | 'payload';
  readonly status?: number;

  constructor(kind: ApiError['kind'], status?: number) {
    super(kind);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
  }
}

export type RequestOptions = RequestInit & { timeoutMs?: number };

export function createHttpClient(value: string | undefined, fetcher: typeof fetch = fetch, allowLocalAuth = false) {
  return async function request(path: string, signal?: AbortSignal, init: RequestOptions = {}): Promise<unknown> {
    let url: URL;
    try {
      if (!value?.trim()) throw new Error();
      url = new URL(value.trim());
      if (!['http:', 'https:'].includes(url.protocol) || !url.hostname || url.username || url.password ||
          url.pathname !== '/' || url.search || url.hash) throw new Error();
      if (!path.startsWith('/api/v1/') || new URL(path, url).origin !== url.origin) throw new Error();
      const local = /^(127\.0\.0\.1|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(url.hostname)
        && /^\d+\.\d+\.\d+\.\d+$/.test(url.hostname);
      const route = new URL(path, url).pathname;
      const sensitive = route.startsWith('/api/v1/auth/') || new Headers(init.headers).has('authorization');
      if (sensitive && url.protocol !== 'https:' && !(allowLocalAuth && local)) {
        throw new Error();
      }
    } catch {
      throw new ApiError('config');
    }
    const { timeoutMs = 8000, ...requestInit } = init;
    const controller = new AbortController();
    const cancel = () => controller.abort();
    if (signal?.aborted) cancel();
    signal?.addEventListener('abort', cancel, { once: true });
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      cancel();
    }, timeoutMs);
    try {
      const response = await fetcher(new URL(path, url).href, {
        ...requestInit, redirect: 'error',
        headers: { Accept: 'application/json', ...requestInit.headers }, signal: controller.signal,
      });
      if (!response.ok) throw new ApiError('http', response.status);
      if (response.status === 204) return null;
      try {
        return await response.json();
      } catch {
        throw new ApiError('payload');
      }
    } catch (error) {
      if (timedOut) throw new ApiError('timeout');
      if (error instanceof ApiError) throw error;
      throw new ApiError('network');
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', cancel);
    }
  };
}
