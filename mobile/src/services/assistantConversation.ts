import type { AssistantConversation, TripInput } from '../types/api.ts';
import { ApiError } from './http.ts';
import { parseAssistant } from './assistant.ts';
import { parsePlannerAnswer } from './planner.ts';

export type ConversationRequest = { message: string; language?: 'fr' | 'en' | 'ar';
  state?: Record<string, unknown>; draft?: TripInput; confirmation?: boolean };

export function conversationBody(input: ConversationRequest) { return JSON.stringify(input); }

export function appendStable<T extends { id: string }>(messages: T[], message: T, append = true) {
  if (!append || messages.some(item => item.id === message.id)) return messages;
  return [...messages, message];
}

export function parseConversation(value: unknown): AssistantConversation {
  const data = value as Partial<AssistantConversation> | null;
  if (!data || !['rag', 'planner'].includes(data.kind ?? '') || !data.state || typeof data.state !== 'object') {
    throw new ApiError('payload');
  }
  if (data.kind === 'rag' && !data.rag) throw new ApiError('payload');
  if (data.kind === 'planner' && !data.planner) throw new ApiError('payload');
  if (data.rag) parseAssistant(data.rag);
  if (data.planner) parsePlannerAnswer(data.planner);
  return data as AssistantConversation;
}

export function assistantError(error: unknown) {
  if (!(error instanceof ApiError)) return 'Erreur inattendue. Réessayez.';
  if (error.kind === 'timeout') return 'La réponse prend trop de temps. Réessayez dans quelques instants.';
  if (error.kind === 'network') return 'Le service est inaccessible. Vérifiez votre connexion puis réessayez.';
  if (error.kind === 'http' && error.status === 429) return 'Trop de requêtes. Attendez quelques secondes puis réessayez.';
  if (error.kind === 'http' && error.status === 503) return 'Le service est temporairement indisponible ou occupé. Réessayez.';
  if (error.kind === 'http' && [502, 504].includes(error.status ?? 0)) return 'Le service n’a pas répondu à temps. Réessayez après quelques secondes.';
  if (error.kind === 'http' && error.status === 500) return 'Le serveur a rencontré une erreur interne. La conversation est conservée.';
  if (error.kind === 'http') return `Le serveur a répondu avec l’erreur ${error.status ?? 'HTTP'}.`;
  return 'La réponse du serveur est invalide. Réessayez.';
}
