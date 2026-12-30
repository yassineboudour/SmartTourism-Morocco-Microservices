import assert from 'node:assert/strict';
import test from 'node:test';
import { submitRegistration, validateForm, visibleFormError } from '../src/services/authValidation.ts';
import { ApiError } from '../src/services/http.ts';

const form = (password, confirmation = password) => ({
  name: 'Utilisateur test', email: 'test@example.com', password, confirmation,
});

test('registration length matches the backend for ASCII, accents and astral Unicode', () => {
  for (const character of ['a', 'é', '🌿']) {
    for (const length of [0, 11, 12, 128, 129]) {
      const issue = validateForm(form(character.repeat(length)));
      assert.equal(issue, length === 12 || length === 128 ? null : 'Utilisez entre 12 et 128 caractères.');
    }
  }
});

test('editing the fields replaces or clears the previous inline error', () => {
  assert.equal(visibleFormError(false, validateForm(form('')), null), null);
  assert.match(visibleFormError(true, validateForm(form('a'.repeat(11))), null), /12 et 128/);
  assert.equal(visibleFormError(true, validateForm(form('a'.repeat(12), '')), null),
    'Les mots de passe ne correspondent pas.');
  assert.equal(visibleFormError(true, validateForm(form('a'.repeat(12))), null), null);
  assert.equal(visibleFormError(true, null, 'Service indisponible.'), 'Service indisponible.');
});

test('invalid registration skips the server and valid registration opens login after success', async () => {
  const calls = [];
  const register = async (name, email, password) => {
    assert.equal(name, 'Utilisateur test');
    assert.equal(email, 'test@example.com');
    assert.equal(Array.from(password).length, 12);
    calls.push('registered');
  };
  const navigate = path => calls.push(path);
  await submitRegistration(form(''), register, navigate);
  assert.deepEqual(calls, []);
  await submitRegistration(form('🌿'.repeat(12)), register, navigate);
  assert.deepEqual(calls, ['registered', '/login']);
});

test('a FastAPI error leaves the values available and does not navigate', async () => {
  const input = form('é'.repeat(12));
  const previous = { ...input };
  await assert.rejects(submitRegistration(input, async () => { throw new ApiError('http', 422); },
    () => assert.fail('Navigation was not expected')), { status: 422 });
  assert.deepEqual(input, previous);
});
