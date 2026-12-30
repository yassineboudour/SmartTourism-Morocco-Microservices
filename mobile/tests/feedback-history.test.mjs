import assert from 'node:assert/strict';
import test from 'node:test';
import { feedbackBody, historyBody, parseFeedbackItem, parseFeedbackSummary, parseHistoryList } from '../src/services/feedback.ts';

test('feedbackBody serializes valid feedback and rejects invalid verdict', () => {
  const parsed = JSON.parse(feedbackBody({ target_type: 'rag', target_ref: 'bahia-1', verdict: 'helpful', rating: 5 }));
  assert.equal(parsed.verdict, 'helpful');
  assert.equal(parsed.rating, 5);
  assert.throws(() => feedbackBody({ target_type: 'rag', target_ref: '', verdict: 'helpful' }));
});

test('parseFeedbackItem and parseFeedbackSummary validate contracts', () => {
  const item = parseFeedbackItem({
    id: '00000000-0000-0000-0000-000000000001',
    target_type: 'planner',
    target_ref: 'rabat-2d',
    verdict: 'inaccurate',
    created_at: '2026-12-30T00:00:00Z',
  });
  assert.equal(item.target_type, 'planner');
  const summary = parseFeedbackSummary({
    total: 4,
    helpful_rate: 0.75,
    average_rating: 4.5,
    by_verdict: { helpful: 3, inaccurate: 1 },
    by_target: { rag: { helpful: 3, inaccurate: 1 } },
  });
  assert.equal(summary.helpful_rate, 0.75);
});

test('historyBody and parseHistoryList validate interaction history', () => {
  const body = JSON.parse(historyBody({ kind: 'rag', summary: 'Que visiter à Marrakech ?' }));
  assert.equal(body.kind, 'rag');
  const list = parseHistoryList([{
    id: '00000000-0000-0000-0000-000000000002',
    kind: 'planner',
    summary: 'Rabat 2j',
    metadata: {},
    created_at: '2026-12-30T00:00:00Z',
  }]);
  assert.equal(list.length, 1);
  assert.throws(() => parseHistoryList({ bad: true }));
});
