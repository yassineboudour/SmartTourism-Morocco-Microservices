import type { AssistantInput, AssistantResponse } from '../types/api';
import { ApiError } from './http.ts';

export function assistantBody(input: AssistantInput) { return JSON.stringify(input); }
export function parseAssistant(value: unknown): AssistantResponse {
  const data = value as Partial<AssistantResponse> | null;
  if (!data || typeof data.answer !== 'string' || !data.answer.trim() ||
      !['fr', 'en', 'ar'].includes(data.language ?? '') || typeof data.status !== 'string' ||
      !Array.isArray(data.citations) || !Array.isArray(data.sources) || !Array.isArray(data.limitations) ||
      !Array.isArray(data.recommended_places) || !Array.isArray(data.retrieved_places) ||
      data.citations.some(citation => !Number.isSafeInteger(citation.id) || !Number.isSafeInteger(citation.place_id) ||
        !Array.isArray(citation.sources) || !Array.isArray(citation.evidence_quotes))) throw new ApiError('payload');
  return data as AssistantResponse;
}

export const questionSuggestions = [
  'Je suis à Casablanca et je veux partir à Rabat',
  'Que visiter à Marrakech ?', 'Quels monuments découvrir à Rabat ?', 'Je cherche des musées à Fès.',
  'What can I visit in Casablanca?', 'ماذا يمكنني زيارة في مراكش؟',
];
