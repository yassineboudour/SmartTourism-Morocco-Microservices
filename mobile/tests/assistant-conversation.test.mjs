import assert from 'node:assert/strict';
import test from 'node:test';
import { appendStable, assistantError, conversationBody, parseConversation } from '../src/services/assistantConversation.ts';
import { ApiError } from '../src/services/http.ts';

const rag = { answer: 'Palais Bahia [1]', intent: 'documentary', language: 'fr', status: 'answer',
  recommended_places: [], retrieved_places: [], citations: [], sources: [], limitations: [],
  generation_mode: 'extractive', latency_ms: { total: 12 }, model: 'qwen' };
const planner = { intent: 'create_trip', answer: 'Combien de voyageurs ?', requires_confirmation: false,
  missing_fields: ['travelers'], plan: null, tools_used: [], memory: {} };

test('unified assistant accepts RAG and planner responses', () => {
  assert.equal(parseConversation({ kind: 'rag', rag, planner: null, state: {} }).rag.answer, 'Palais Bahia [1]');
  assert.deepEqual(parseConversation({ kind: 'planner', rag: null, planner, state: { days: 3 } }).planner.missing_fields, ['travelers']);
});

test('stable ids and retry do not duplicate the user message', () => {
  const message = { id: 'conversation-user-1', role: 'user', text: 'Marrakech' };
  const once = appendStable([], message);
  assert.strictEqual(appendStable(once, message), once);
  assert.strictEqual(appendStable(once, { ...message, id: 'ignored' }, false), once);
});

test('conversation sends structured context and reports actionable failures', () => {
  assert.deepEqual(JSON.parse(conversationBody({ message: '1 personne', state: { days: 3 } })),
    { message: '1 personne', state: { days: 3 } });
  assert.match(assistantError(new ApiError('timeout')), /trop de temps/);
  assert.match(assistantError(new ApiError('http', 503)), /temporairement indisponible/);
  assert.match(assistantError(new ApiError('network')), /connexion/);
});
