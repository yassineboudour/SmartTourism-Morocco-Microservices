import type { TripPlan } from '../types/api.ts';

let active: TripPlan | null = null;
export function activeTrip() { return active; }
export function setActiveTrip(plan: TripPlan | null) { active = plan; }
