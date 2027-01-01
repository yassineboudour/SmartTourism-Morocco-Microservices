export interface Health {
  status: 'ok' | 'degraded';
  api: 'ok';
  postgresql: boolean;
  ollama: boolean;
  recommender: boolean;
}

export interface MapPlace {
  place_id: number;
  name: string;
  category: string;
  latitude: number | null;
  longitude: number | null;
}

export interface PlaceSummary extends MapPlace {
  city: string | null;
  city_source: string | null;
  region: string | null;
  documentary_status: string;
  description_excerpt?: string | null;
}

export interface CatalogueFilters {
  city_aliases?: Record<string, string[]>;
  categories: string[];
  cities: string[];
}

export interface PlacePage {
  items: PlaceSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface PlaceDetail extends PlaceSummary {
  reviewed_context?: {context: Record<"fr" | "en" | "ar", string>; title: string; url: string; reviewed: string} | null;
  osm_observation?: { extracted: string; url: string; facts: {key: string; value: string}[] } | null;
  description: string | null;
  description_type: string;
  sources: { type: string; url: string | null }[];
  quality_flags: string[];
  external_id: string | null;
}

export type HistoricalRecord = {
  id: number; source_file: string; historical: true; freshness_note: string;
};
export type GovernmentHotel = HistoricalRecord & {
  province: string | null; name: string; classification: string | null; email: string | null;
  phone: string | null; fax: string | null; address: string | null; reference_year: number;
};
export type GovernmentAgency = HistoricalRecord & {
  name: string; address: string; city: string; contact_details: string | null;
  approval: string | null; recorded_year: string | null;
};
export type GovernmentGuide = HistoricalRecord & {
  last_name: string; first_name: string | null; city: string; category: string;
  working_language: string | null;
};
export type GovernmentStatistic = HistoricalRecord & {
  indicator: string; dimension_value: string | null; year: number | null; period: string | null;
  value: number; unit: string | null; is_aggregate: boolean;
};
export type GovernmentRecord = GovernmentHotel | GovernmentAgency | GovernmentGuide | GovernmentStatistic;
export interface GovernmentPage<T extends GovernmentRecord = GovernmentRecord> {
  items: T[]; total: number; limit: number; offset: number;
}
export interface TravelFilters {
  hotel_provinces: string[]; hotel_classifications: string[]; agency_cities: string[];
  guide_cities: string[]; guide_categories: string[]; statistic_indicators: string[];
}
export interface RecommendationItem {
  place_id: number; name: string; category: string; rank: number; score: number;
  distance_km: number; latitude: number; longitude: number; city: string | null;
  description_excerpt?: string | null; explanation: string;
}
export interface Recommendations {
  items: RecommendationItem[]; limitations: string[];
  reference: 'user_coordinates' | 'median_of_confirmed_city_records';
}
export interface RecommendationInput {
  city?: string; categories: string[]; latitude?: number; longitude?: number;
  radius_km: number; limit: number; diversity: boolean;
}
export interface AssistantSource { type: string; url: string | null; title?: string }
export interface AssistantCitation { id: number; place_id: number; sources: AssistantSource[]; evidence_quotes: string[] }
export interface AssistantResponse {
  answer: string; intent: string; language: 'fr' | 'en' | 'ar'; status: string;
  recommended_places: RecommendationItem[]; retrieved_places: { place_id?: number; name?: string; category?: string }[];
  citations: AssistantCitation[]; sources: AssistantSource[]; limitations: string[];
  generation_mode: string; latency_ms: Record<string, number>; model: string;
}
export interface AssistantInput {
  message: string; language?: 'fr' | 'en' | 'ar'; preferences?: string[]; limit?: number;
}
export type PlannerCost = { category: 'accommodation' | 'intercity_transport' | 'local_transport' | 'food' | 'activities' | 'other';
  amount?: number; pricing: 'verified' | 'user_provided' | 'indicative' | 'unknown'; source?: string;
  reference_date?: string; included?: boolean; already_paid?: boolean; note?: string };
export interface TripInput {
  destination: string; origin?: string; days: number; travelers: number; interests: string[];
  pace: 'slow' | 'balanced' | 'active'; mobility: 'standard' | 'reduced_mobility';
  transport: 'walking' | 'public_transport' | 'car' | 'mixed' | 'unknown'; available_hours_per_day: number;
  include_place_ids: number[]; avoid_place_ids: number[];
  budget: { budget: number; scope: 'total' | 'per_person'; currency: 'MAD'; travelers: number; days: number;
    comfort: 'economy' | 'standard' | 'comfortable'; prefer_free: boolean; costs: PlannerCost[] };
}
export type WeatherCondition = 'clear' | 'partly_cloudy' | 'cloudy' | 'fog' | 'rain' | 'storm' | 'snow';

export interface DayWeather {
  date: string;
  condition: WeatherCondition;
  label_fr: string;
  temp_min_c: number;
  temp_max_c: number;
  precipitation_probability_pct?: number | null;
  advisory?: string | null;
  source: 'open-meteo';
}

export interface TravelLeg {
  distance_km: number;
  distance_kind: 'straight_line' | 'road';
  duration_minutes?: number | null;
  duration_note: string;
}

export interface DayPlan {
  day: number;
  straight_line_distance_km: number;
  visit_minutes: number;
  notes: string[];
  theme?: string | null;
  weather?: DayWeather | null;
  visits: {
    place_id: number;
    name: string;
    category: string;
    latitude: number;
    longitude: number;
    city: string | null;
    visit_minutes: number;
    segment?: 'en_route' | 'destination';
    time_slot?: 'morning' | 'midday' | 'afternoon' | null;
    detour_km?: number | null;
    highlights?: string[];
    from_previous: null | TravelLeg;
  }[];
}

export interface TripPlan {
  plan_id: string | null;
  request: TripInput;
  days: DayPlan[];
  budget: {
    available_total: number | string;
    known_total: number | string;
    payable_total: number | string;
    remaining_known: number | string;
    status: 'within_known_costs' | 'over_budget' | 'indeterminate';
    unknown_categories: string[];
    warnings: string[];
  };
  alternatives: { place_id: number; name: string; category: string }[];
  en_route_alternatives?: { place_id: number; name: string; category: string; city?: string | null; detour_km?: number | null }[];
  route_summary?: { origin: string; destination: string; corridor_distance_km: number; en_route_stops: number; destination_stops: number } | null;
  route_geometry?: [number, number][] | null;
  warnings: string[];
  methodology: Record<string, unknown>;
}
export interface PlannerAnswer { intent: string; answer: string; requires_confirmation: boolean;
  missing_fields: string[]; plan: TripPlan | null; tools_used: string[]; memory: Record<string, unknown> }
export interface AssistantConversation {
  kind: 'rag' | 'planner'; rag: AssistantResponse | null; planner: PlannerAnswer | null;
  state: Record<string, unknown>;
}
export type HistoryKind = 'search' | 'recommendation' | 'rag' | 'planner' | 'place';
export interface HistoryInput { kind: HistoryKind; summary: string; metadata?: Record<string, unknown> }
export interface HistoryEntry { id: string; kind: HistoryKind; summary: string; metadata: Record<string, unknown>; created_at: string }
export type FeedbackTarget = 'rag' | 'recommendation' | 'planner' | 'place';
export type FeedbackVerdict = 'helpful' | 'inaccurate' | 'incomplete';
export interface FeedbackInput { target_type: FeedbackTarget; target_ref: string; verdict: FeedbackVerdict; rating?: number; comment?: string }
export interface FeedbackItem extends FeedbackInput { id: string; created_at: string }
export interface FeedbackSummary { total: number; helpful_rate: number; average_rating: number | null; by_verdict: Record<string, number>; by_target: Record<string, Record<string, number>> }
