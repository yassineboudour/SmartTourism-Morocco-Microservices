import assert from 'node:assert/strict';
import test from 'node:test';
import { assistantBody, parseAssistant, questionSuggestions } from '../src/services/assistant.ts';
const response = { answer: 'Palais Bahia [1]', intent: 'documentary', language: 'fr', status: 'answer',
  recommended_places: [], retrieved_places: [{ place_id: 70 }], citations: [{ id: 1, place_id: 70, sources: [], evidence_quotes: ['preuve'] }],
  sources: [], limitations: [], generation_mode: 'extractive', latency_ms: { total: 10 }, model: 'local' };
test('assistant request does not persist or send conversation history', () => {
  assert.deepEqual(JSON.parse(assistantBody({ message: 'Que visiter ?' })), { message: 'Que visiter ?' });
  assert.ok(questionSuggestions.some(value => /[\u0600-\u06ff]/.test(value)));
});
test('assistant validates grounded citations and multilingual response', () => {
  assert.equal(parseAssistant(response).citations[0].place_id, 70);
  assert.equal(parseAssistant({ ...response, language: 'ar', answer: 'قصر الباهية [1]' }).language, 'ar');
  assert.throws(() => parseAssistant({ ...response, citations: [{ id: 1, place_id: '70' }] }));
});
