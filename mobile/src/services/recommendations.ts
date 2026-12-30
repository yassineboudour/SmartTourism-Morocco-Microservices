import type { RecommendationInput, Recommendations } from '../types/api';
import { ApiError } from './http.ts';
export function recommendationBody(input: RecommendationInput) { return JSON.stringify(input); }
export function parseRecommendations(value: unknown): Recommendations {
  const data = value as Partial<Recommendations> | null;
  if (!data || !Array.isArray(data.items) || !Array.isArray(data.limitations) ||
      !['user_coordinates', 'median_of_confirmed_city_records'].includes(data.reference ?? '') ||
      data.items.some(item => !item || !Number.isSafeInteger(item.place_id) || typeof item.name !== 'string' ||
        typeof item.category !== 'string' || !Number.isFinite(item.distance_km) || typeof item.explanation !== 'string'))
    throw new ApiError('payload');
  return data as Recommendations;
}
