import * as SecureStore from 'expo-secure-store';
import { createContext, type ReactNode, useContext, useEffect, useRef, useState } from 'react';
import { Platform } from 'react-native';
import { apiUrl } from '../config/api';
import { authApi, type User } from './authApi';
import { ApiError } from './http';
import { Session } from './session';
import { setActiveTrip } from './tripSession';

type State = { status: 'loading' | 'welcome' | 'guest' | 'offline' } |
  { status: 'authenticated'; user: User };
type Interface = {
  state: State; restore(): Promise<void>; guest(): void;
  login(email: string, password: string): Promise<void>;
  register(name: string, email: string, password: string): Promise<void>;
  logout(): Promise<boolean>;
  authorized(path: string, init?: RequestInit): Promise<unknown>;
};
const Context = createContext<Interface | null>(null);
const key = 'smarttourism.refresh.v1';
const options = { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };
const origin = apiUrl?.trim().replace(/\/$/, '');

async function readRefresh() {
  if (Platform.OS === 'web') return null;
  const saved = await SecureStore.getItemAsync(key, options);
  if (!saved) return null;
  try {
    const record = JSON.parse(saved);
    return record?.origin === origin && typeof record?.token === 'string' ? record.token : null;
  } catch {
    return null;
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: 'loading' });
  const handleExpiredRef = useRef<() => void>(() => {});
  handleExpiredRef.current = () => {
    setActiveTrip(null);
    setState(current => current.status === 'authenticated' ? { status: 'welcome' } : current);
  };
  const ref = useRef<Session | null>(null);
  ref.current ??= new Session(authApi, {
    read: readRefresh,
    save: token => Platform.OS === 'web' ? Promise.reject(new ApiError('config'))
      : SecureStore.setItemAsync(key, JSON.stringify({ origin, token }), options),
    clear: () => Platform.OS === 'web' ? Promise.resolve() : SecureStore.deleteItemAsync(key, options),
  }, () => handleExpiredRef.current());
  const session = ref.current;

  async function restore() {
    setState({ status: 'loading' });
    try {
      const user = await session.profile();
      setState({ status: 'authenticated', user });
    } catch (error) {
      setState({ status: error instanceof ApiError && error.status === 401 ? 'welcome' : 'offline' });
    }
  }
  useEffect(() => { void restore(); }, []);

  async function login(email: string, password: string) {
    if (Platform.OS === 'web') throw new ApiError('config');
    const user = await session.signIn(email, password);
    setState({ status: 'authenticated', user });
  }

  async function logout() {
    setState({ status: 'loading' });
    try {
      const revoked = await session.signOut();
      setActiveTrip(null);
      setState({ status: 'welcome' });
      return revoked;
    } catch {
      setState({ status: 'offline' });
      throw new Error('secureStorage');
    }
  }
  async function authorized(path: string, init?: RequestInit) {
    try {
      return await session.authorized(token => authApi.authorized(token, path, init));
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleExpiredRef.current();
      }
      throw error;
    }
  }
  return <Context.Provider value={{
    state, restore, guest: () => { setActiveTrip(null); setState({ status: 'guest' }); }, login, logout,
    authorized,
    register: async (name, email, password) => {
      if (Platform.OS === 'web') throw new ApiError('config');
      await authApi.register(name, email, password);
    },
  }}>{children}</Context.Provider>;
}

export function useSession() {
  const context = useContext(Context);
  if (!context) throw new Error('SessionProvider is missing');
  return context;
}
