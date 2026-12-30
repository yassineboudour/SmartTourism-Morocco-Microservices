import type { PlannerAnswer, TripInput, TripPlan } from '../types/api.ts';
import { ApiError } from './http.ts';

export function plannerBody(input: TripInput) { return JSON.stringify(input); }

export function parseTrip(value: unknown): TripPlan {
  const plan = value as Partial<TripPlan> | null;
  if (!plan || !Array.isArray(plan.days) || !plan.budget || !plan.request || !Array.isArray(plan.warnings) ||
      plan.days.some(day => !Number.isSafeInteger(day.day) || !Array.isArray(day.visits) ||
        day.visits.some(visit => !Number.isSafeInteger(visit.place_id) || typeof visit.name !== 'string' ||
          !Number.isFinite(visit.latitude) || !Number.isFinite(visit.longitude)))) throw new ApiError('payload');
  return plan as TripPlan;
}

export function parsePlannerAnswer(value: unknown): PlannerAnswer {
  const answer = value as Partial<PlannerAnswer> | null;
  if (!answer || typeof answer.intent !== 'string' || typeof answer.answer !== 'string' ||
      !Array.isArray(answer.missing_fields) || !Array.isArray(answer.tools_used)) throw new ApiError('payload');
  if (answer.plan) parseTrip(answer.plan);
  return answer as PlannerAnswer;
}
