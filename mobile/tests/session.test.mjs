import assert from 'node:assert/strict';
import test from 'node:test';
import { Session } from '../src/services/session.ts';
import { ApiError, createHttpClient } from '../src/services/http.ts';
import { sessionDestination, validateForm } from '../src/services/authValidation.ts';

const A = 'a'.repeat(64), B = 'b'.repeat(64), C = 'c'.repeat(64), D = 'd'.repeat(64);
const user = { id: 'id', display_name: 'Essai', email: 'test@example.com' };
const tokens = (access, refresh) => ({ access_token: access, refresh_token: refresh, expires_in: 900 });

function fixture(initial = null) {
  let value = initial;
  const vault = { read: async () => value, save: async token => { value = token; },
    clear: async () => { value = null; } };
  let refreshes = 0;
  const api = { login: async () => tokens(A, B), me: async () => user,
    refresh: async token => { assert.equal(token, B); refreshes++; return tokens(C, D); },
    logout: async token => assert.equal(token, D) };
  return { vault, api, refreshes: () => refreshes };
}

test('welcome, guest and authenticated navigation states and form constraints', () => {
  assert.equal(sessionDestination('welcome'), '/welcome');
  assert.equal(sessionDestination('guest'), '/(tabs)');
  assert.equal(sessionDestination('authenticated'), '/(tabs)');
  assert.ok(validateForm({ email: 'bad', password: 'valid length' }));
  assert.ok(validateForm({ email: 'test@example.com', password: 'short', name: 'Test' }));
  assert.ok(validateForm({ email: 'test@example.com', password: 'valid password', name: 'Test', confirmation: 'wrong' }));
  assert.equal(validateForm({ email: 'test@example.com', password: 'valid password', name: 'Test' }), null);
});

test('sign-in persists only refresh, restart refreshes once, logout clears', async () => {
  const { api, vault, refreshes } = fixture();
  const session = new Session(api, vault);
  assert.deepEqual(await session.signIn('test@example.com', 'sample'), user);
  assert.equal(await vault.read(), B);
  const reopened = new Session(api, vault);
  await Promise.all([reopened.profile(), reopened.profile()]);
  assert.equal(refreshes(), 1);
  assert.equal(await vault.read(), D);
  assert.equal(await reopened.signOut(), true);
  assert.equal(await vault.read(), null);
  await assert.rejects(reopened.profile(), { status: 401 });
});

test('offline restore preserves the secret and revoked refresh clears it', async () => {
  const { api, vault } = fixture(B);
  api.refresh = async () => { throw new ApiError('network'); };
  const session = new Session(api, vault);
  await assert.rejects(session.profile(), { kind: 'network' });
  assert.equal(await vault.read(), B);
  api.refresh = async () => { throw new ApiError('http', 401); };
  await assert.rejects(session.profile(), { status: 401 });
  assert.equal(await vault.read(), null);
});

test('rejected access triggers a single refresh and retry', async () => {
  const { api, vault, refreshes } = fixture();
  const session = new Session(api, vault);
  await session.signIn('test@example.com', 'sample');
  api.me = async token => {
    if (token === A) throw new ApiError('http', 401);
    assert.equal(token, C);
    return user;
  };
  assert.deepEqual(await session.profile(), user);
  assert.equal(refreshes(), 1);
});

test('offline logout clears local credentials and reports unconfirmed revocation', async () => {
  const { api, vault } = fixture(B);
  api.logout = async () => { throw new ApiError('network'); };
  assert.equal(await new Session(api, vault).signOut(), false);
  assert.equal(await vault.read(), null);
});

test('authentication rejects HTTP by default and refuses external paths', async () => {
  const fake = async (_, init) => {
    assert.equal(init.redirect, 'error');
    return new Response(null, { status: 204 });
  };
  await assert.rejects(createHttpClient('http://192.168.1.50:8000', fake)('/api/v1/auth/logout'), { kind: 'config' });
  await assert.rejects(createHttpClient('http://example.com', fake, true)('/api/v1/auth/logout'), { kind: 'config' });
  await assert.rejects(createHttpClient('https://example.com', fake)('https://other.invalid'), { kind: 'config' });
  assert.equal(await createHttpClient('http://127.0.0.1:8001', fake, true)('/api/v1/auth/logout'), null);
});
