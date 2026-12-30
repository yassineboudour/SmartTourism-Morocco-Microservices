import { apiUrl } from '../config/api';
import { createHttpClient } from './http';

export interface User {
  id: string; display_name: string; email: string; created_at: string; updated_at: string; active: boolean;
}
export interface Tokens {
  access_token: string; refresh_token: string; expires_in: number;
}
export interface AuthApi {
  register(name: string, email: string, password: string): Promise<User>;
  login(email: string, password: string): Promise<Tokens>;
  refresh(token: string): Promise<Tokens>;
  logout(token: string): Promise<unknown>;
  me(token: string): Promise<User>;
  authorized(token: string, path: string, init?: RequestInit): Promise<unknown>;
}

const request = createHttpClient(apiUrl, fetch,
  __DEV__ && process.env.EXPO_PUBLIC_ALLOW_INSECURE_AUTH === 'true');
const post = (path: string, data: object) => request(`/api/v1/auth/${path}`, undefined, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
});

export const authApi: AuthApi = {
  register: async (name, email, password) =>
    await post('register', { display_name: name, email, password }) as User,
  login: async (email, password) => await post('login', { email, password }) as Tokens,
  refresh: async token => await post('refresh', { refresh_token: token }) as Tokens,
  logout: async token => await post('logout', { refresh_token: token }),
  me: async token => await request('/api/v1/auth/me', undefined, {
    headers: { Authorization: `Bearer ${token}` },
  }) as User,
  authorized: async (token, path, init = {}) => await request(path, undefined, {
    ...init, headers: { ...init.headers, Authorization: `Bearer ${token}` },
  }),
};
