import type { Health } from '../types/api.ts';
import { ApiError } from './http.ts';

export function parseHealth(value: unknown): Health {
  if (typeof value !== 'object' || value === null ||
      !('api' in value) || value.api !== 'ok' ||
      !('status' in value) || (value.status !== 'ok' && value.status !== 'degraded') ||
      !('postgresql' in value) || typeof value.postgresql !== 'boolean' ||
      !('ollama' in value) || typeof value.ollama !== 'boolean' ||
      !('recommender' in value) || typeof value.recommender !== 'boolean') {
    throw new ApiError('payload');
  }
  return {
    api: value.api, status: value.status, postgresql: value.postgresql,
    ollama: value.ollama, recommender: value.recommender,
  };
}

export function healthSummary(health: Health) {
  if (!health.ollama) return 'ai-unavailable';
  if (!health.postgresql || !health.recommender || health.status === 'degraded') return 'degraded';
  return 'healthy';
}
