import type { AuthApi, Tokens } from './authApi.ts';
import { ApiError } from './http.ts';

export interface Vault {
  read(): Promise<string | null>;
  save(token: string): Promise<void>;
  clear(): Promise<void>;
}

const rejected = (error: unknown) => error instanceof ApiError && error.status === 401;

export class Session {
  private access: { token: string; expires: number } | null = null;
  private pending: Promise<void> | null = null;
  private generation = 0;
  private writes: Promise<unknown> = Promise.resolve();
  readonly api: AuthApi;
  readonly vault: Vault;
  private readonly onExpired?: () => void;

  constructor(api: AuthApi, vault: Vault, onExpired?: () => void) {
    this.api = api;
    this.vault = vault;
    this.onExpired = onExpired;
  }

  private async expire(generation: number) {
    if (generation !== this.generation) return;
    this.access = null;
    try {
      await this.vault.clear();
    } catch {
      // Preserve the 401 expiry signal even if secure storage fails during cleanup.
    }
    if (generation === this.generation) {
      this.onExpired?.();
    }
  }

  private async store(tokens: Tokens, generation: number) {
    if (!/^[a-f0-9]{64}$/.test(tokens.access_token) ||
        !/^[a-f0-9]{64}$/.test(tokens.refresh_token) ||
        !Number.isFinite(tokens.expires_in) || tokens.expires_in < 1) throw new ApiError('payload');
    const write = this.writes.then(async () => {
      if (generation !== this.generation) return;
      await this.vault.save(tokens.refresh_token);
      if (generation === this.generation) {
        this.access = { token: tokens.access_token, expires: Date.now() + tokens.expires_in * 1000 };
      }
    });
    this.writes = write.catch(() => {});
    await write;
  }

  private refresh() {
    if (this.pending) return this.pending;
    const generation = this.generation;
    this.pending = (async () => {
      const refresh = await this.vault.read();
      if (!refresh || generation !== this.generation) {
        if (generation === this.generation) {
          this.access = null;
          this.onExpired?.();
        }
        throw new ApiError('http', 401);
      }
      try {
        const tokens = await this.api.refresh(refresh);
        if (generation !== this.generation) {
          await this.api.logout(tokens.refresh_token).catch(() => {});
          throw new ApiError('http', 401);
        }
        await this.store(tokens, generation);
      } catch (error) {
        if (rejected(error) && generation === this.generation) {
          await this.expire(generation);
        }
        throw error;
      }
    })().finally(() => { this.pending = null; });
    return this.pending;
  }

  async profile() {
    const generation = this.generation;
    if (!this.access || Date.now() >= this.access.expires) await this.refresh();
    const used = this.access?.token;
    if (!used) throw new ApiError('http', 401);
    try {
      return await this.api.me(used);
    } catch (error) {
      if (!rejected(error)) throw error;
      if (this.access?.token === used) await this.refresh();
      if (!this.access) throw error;
      try {
        return await this.api.me(this.access.token);
      } catch (retryError) {
        if (rejected(retryError)) await this.expire(generation);
        throw retryError;
      }
    }
  }

  async authorized<T>(operation: (token: string) => Promise<T>): Promise<T> {
    const generation = this.generation;
    if (!this.access || Date.now() >= this.access.expires) await this.refresh();
    const used = this.access?.token;
    if (!used) throw new ApiError('http', 401);
    try { return await operation(used); }
    catch (error) {
      if (!rejected(error)) throw error;
      if (this.access?.token === used) await this.refresh();
      if (!this.access) throw error;
      try {
        return await operation(this.access.token);
      } catch (retryError) {
        if (rejected(retryError)) await this.expire(generation);
        throw retryError;
      }
    }
  }

  async signIn(email: string, password: string) {
    const generation = ++this.generation;
    this.access = null;
    const tokens = await this.api.login(email, password);
    try {
      if (generation !== this.generation) throw new ApiError('http', 401);
      await this.store(tokens, generation);
      return await this.profile();
    } catch (error) {
      await this.api.logout(tokens.refresh_token).catch(() => {});
      if (generation === this.generation) {
        this.access = null;
        await this.vault.clear();
      }
      throw error;
    }
  }

  async signOut() {
    ++this.generation;
    this.access = null;
    await this.writes;
    const saved = await this.vault.read();
    await this.vault.clear();
    if (!saved) return true;
    try {
      await this.api.logout(saved);
      return true;
    } catch {
      return false;
    }
  }
}
