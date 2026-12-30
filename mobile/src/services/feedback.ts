import type { FeedbackInput, FeedbackItem, FeedbackSummary, HistoryEntry, HistoryInput } from '../types/api.ts';
import { ApiError } from './http.ts';

const VERDICTS = new Set(['helpful', 'inaccurate', 'incomplete']);
const TARGETS = new Set(['rag', 'recommendation', 'planner', 'place']);
const KINDS = new Set(['search', 'recommendation', 'rag', 'planner', 'place']);

export function feedbackBody(input: FeedbackInput): string {
  const ref = input.target_ref.trim().slice(0, 120);
  if (!TARGETS.has(input.target_type) || !VERDICTS.has(input.verdict) || !ref) {
    throw new ApiError('payload');
  }
  const payload: Record<string, unknown> = {
    target_type: input.target_type,
    target_ref: ref,
    verdict: input.verdict,
  };
  if (input.rating != null) payload.rating = input.rating;
  if (input.comment?.trim()) payload.comment = input.comment.trim().slice(0, 400);
  return JSON.stringify(payload);
}

export function parseFeedbackItem(value: unknown): FeedbackItem {
  const row = value as Partial<FeedbackItem> | null;
  if (!row || typeof row.id !== 'string' || !TARGETS.has(String(row.target_type)) ||
      !VERDICTS.has(String(row.verdict)) || typeof row.target_ref !== 'string' ||
      typeof row.created_at !== 'string') {
    throw new ApiError('payload');
  }
  return row as FeedbackItem;
}

export function parseFeedbackSummary(value: unknown): FeedbackSummary {
  const row = value as Partial<FeedbackSummary> | null;
  if (!row || typeof row.total !== 'number' || typeof row.helpful_rate !== 'number' ||
      !row.by_verdict || typeof row.by_verdict !== 'object' ||
      !row.by_target || typeof row.by_target !== 'object') {
    throw new ApiError('payload');
  }
  return row as FeedbackSummary;
}

export function historyBody(input: HistoryInput): string {
  const summary = input.summary.trim().slice(0, 300);
  if (!KINDS.has(input.kind) || !summary) throw new ApiError('payload');
  return JSON.stringify({ kind: input.kind, summary, metadata: input.metadata ?? {} });
}

export function parseHistoryList(value: unknown): HistoryEntry[] {
  if (!Array.isArray(value)) throw new ApiError('payload');
  for (const item of value) {
    const row = item as Partial<HistoryEntry> | null;
    if (!row || typeof row.id !== 'string' || !KINDS.has(String(row.kind)) ||
        typeof row.summary !== 'string' || typeof row.created_at !== 'string') {
      throw new ApiError('payload');
    }
  }
  return value as HistoryEntry[];
}
