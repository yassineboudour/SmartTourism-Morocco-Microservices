import { apiUrl } from '../config/api.ts';
import type { AssistantInput, CatalogueFilters, FeedbackInput, HistoryInput, PlaceDetail, PlacePage, MapPlace, TravelFilters, RecommendationInput, TripInput } from '../types/api.ts';
import { parseHealth } from './health.ts';
import { ApiError, createHttpClient } from './http.ts';
import { placesPath } from './discovery.ts';

import { markersPath, nearbyPath } from './geo.ts';
import { mapPoint } from './catalogue.ts';
import { parseGovernmentPage, travelPath, type TravelKind } from './travel.ts';
import { parseRecommendations, recommendationBody } from './recommendations.ts';
import { assistantBody, parseAssistant } from './assistant.ts';
import { parsePlannerAnswer, parseTrip, plannerBody } from './planner.ts';
import { conversationBody, parseConversation, type ConversationRequest } from './assistantConversation.ts';
import { feedbackBody, historyBody, parseFeedbackItem, parseFeedbackSummary, parseHistoryList } from './feedback.ts';

function markers(data: unknown): MapPlace[] {
  if (!Array.isArray(data) || data.some(item => !item || !Number.isSafeInteger(item.place_id) ||
      typeof item.name !== 'string' || typeof item.category !== 'string' ||
      !mapPoint(item.latitude, item.longitude))) throw new ApiError('payload');
  return data;
}

const get = createHttpClient(apiUrl);
export type AuthorizedRequest = (path: string, init?: RequestInit) => Promise<unknown>;

export const api = {
  health: async (signal?: AbortSignal) => parseHealth(await get('/api/v1/health', signal)),
  catalogueFilters: async (signal?: AbortSignal) => {
    const data = await get('/api/v1/places/filters', signal) as Partial<CatalogueFilters> | null;
    if (!data || !Array.isArray(data.categories) || !Array.isArray(data.cities) ||
        [...data.categories, ...data.cities].some(value => typeof value !== 'string')) throw new ApiError('payload');
    if (data.city_aliases != null && (typeof data.city_aliases !== 'object' || Array.isArray(data.city_aliases) ||
        Object.values(data.city_aliases).some(group => !Array.isArray(group) || group.some(v => typeof v !== 'string')))) {
      throw new ApiError('payload');
    }
    return data as CatalogueFilters;
  },
  places: async (signal?: AbortSignal, filters: Parameters<typeof placesPath>[0] = {}) => {
    const page = await get(placesPath(filters), signal) as Partial<PlacePage> | null;
    if (!page || !Array.isArray(page.items) || typeof page.total !== 'number' ||
        page.items.some(item => !item || !Number.isSafeInteger(item.place_id) ||
          typeof item.name !== 'string' || typeof item.category !== 'string')) {
      throw new ApiError('payload');
    }
    return page as PlacePage;
  },
  mapPlaces: async (bounds: Parameters<typeof markersPath>[0], category: string, signal: AbortSignal) =>
    markers(await get(markersPath(bounds, category), signal)),
  nearby: async (point: Parameters<typeof nearbyPath>[0], radius: number, signal: AbortSignal) => {
    const data = markers(await get(nearbyPath(point, radius), signal)) as (MapPlace & { distance_km: number })[];
    if (data.some(item => !Number.isFinite(item.distance_km) || item.distance_km < 0)) throw new ApiError('payload');
    return data;
  },
  place: async (id: number, signal?: AbortSignal) => {
    const place = await get(`/api/v1/places/${id}`, signal) as Partial<PlaceDetail> | null;
    if (!place || place.place_id !== id || typeof place.name !== 'string' ||
        typeof place.category !== 'string' ||
        (place.description != null && typeof place.description !== 'string') ||
        !Array.isArray(place.quality_flags) || !Array.isArray(place.sources) ||
        place.sources.some(source => !source || (source.url != null && typeof source.url !== 'string'))) {
      throw new ApiError('payload');
    }
    return place as PlaceDetail;
  },
  travelFilters: async (signal?: AbortSignal) => {
    const data = await get('/api/v1/travel/filters', signal) as Partial<TravelFilters> | null;
    const keys: (keyof TravelFilters)[] = ['hotel_provinces', 'hotel_classifications', 'agency_cities',
      'guide_cities', 'guide_categories', 'statistic_indicators'];
    if (!data || keys.some(key => !Array.isArray(data[key]) || data[key]?.some(value => typeof value !== 'string'))) {
      throw new ApiError('payload');
    }
    return data as TravelFilters;
  },
  travel: async (kind: TravelKind, signal?: AbortSignal,
    filters: Record<string, string | number | undefined> = {}) =>
    parseGovernmentPage(await get(travelPath(kind, filters), signal)),
  recommendations: async (input: RecommendationInput, signal?: AbortSignal) => parseRecommendations(await get(
    '/api/v1/recommendations', signal, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: recommendationBody(input) })),
  assistant: async (input: AssistantInput, signal?: AbortSignal) => parseAssistant(await get(
    '/api/v1/assistant/chat', signal, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: assistantBody(input) })),
  assistantConversation: async (input: ConversationRequest, signal?: AbortSignal) => parseConversation(await get(
    '/api/v1/assistant/conversation', signal, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: conversationBody(input), timeoutMs: 105000 })),
  generateTrip: async (input: TripInput, signal?: AbortSignal) => parseTrip(await get(
    '/api/v1/planner/generate', signal, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: plannerBody(input), timeoutMs: 30000 })),
  plannerConversation: async (message: string, draft: TripInput, confirmation = false, signal?: AbortSignal, language: 'fr' | 'en' | 'ar' = 'fr') => parsePlannerAnswer(await get(
    '/api/v1/planner/conversation', signal, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, language, draft, confirmation }), timeoutMs: 30000 })),
  saveTrip: async (plan: unknown, authorized: AuthorizedRequest) => {
    const payload = plan && typeof plan === 'object' && 'request' in plan
      ? (plan as { request: unknown }).request
      : plan;
    return parseTrip(await authorized('/api/v1/planner/trips', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    }));
  },
  savedTrips: async (authorized: AuthorizedRequest) => {
    const value = await authorized('/api/v1/planner/trips');
    if (!Array.isArray(value)) throw new ApiError('payload');
    return value.map(parseTrip);
  },
  deleteTrip: async (id: string, authorized: AuthorizedRequest) => authorized(`/api/v1/planner/trips/${id}`, { method: 'DELETE' }),
  submitFeedback: async (input: FeedbackInput, authorized: AuthorizedRequest) =>
    parseFeedbackItem(await authorized('/api/v1/feedback', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: feedbackBody(input),
    })),
  myFeedback: async (authorized: AuthorizedRequest) => {
    const value = await authorized('/api/v1/feedback/mine');
    if (!Array.isArray(value)) throw new ApiError('payload');
    return value.map(parseFeedbackItem);
  },
  feedbackSummary: async (signal?: AbortSignal) => parseFeedbackSummary(await get('/api/v1/feedback/summary', signal)),
  history: async (authorized: AuthorizedRequest) => parseHistoryList(await authorized('/api/v1/history')),
  recordHistory: async (input: HistoryInput, authorized: AuthorizedRequest) =>
    authorized('/api/v1/history', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: historyBody(input),
    }),
  deleteHistory: async (id: string, authorized: AuthorizedRequest) =>
    authorized(`/api/v1/history/${id}`, { method: 'DELETE' }),
};

export async function loadDiscovery(signal: AbortSignal, source: Pick<typeof api, 'places'> = api) {
  const { items } = await source.places(signal, { limit: 4 });
  return items.map(place => ({ ...place, description: place.description_excerpt ?? '' }));
}
