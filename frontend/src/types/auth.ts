import type { PlayedGameEntry } from "./qa";
import type { Locale } from "./recipe";

export type AccountTier = "guest" | "member" | "supporter_1" | "supporter_2";

export interface UserProfile {
  user_id: string;
  email?: string | null;
  display_name: string;
  avatar_url?: string | null;
  tier: AccountTier;
  ads_removed_forever: boolean;
  ui_locale: Locale;
}

export interface AdPolicy {
  banner_enabled: boolean;
  preroll_enabled: boolean;
  ads_enabled_flag: boolean;
}

export interface QuotaSnapshot {
  kst_date: string;
  qa_used: number;
  qa_limit: number;
  qa_remaining: number;
  upload_used: number;
  upload_limit: number;
  upload_remaining: number;
  resets_at_kst: string;
}

export interface MeResponse {
  authenticated: boolean;
  tier: AccountTier;
  user?: UserProfile | null;
  ads: AdPolicy;
  quota: QuotaSnapshot;
  is_admin?: boolean;
}

export interface TierSpecItem {
  tier: AccountTier;
  qa_limit: number;
  upload_limit: number;
  upload_priority: number;
  ad_free: boolean;
}

export interface TiersPolicyResponse {
  tiers: TierSpecItem[];
}

export interface PlayedGamesSyncRequest {
  games: PlayedGameEntry[];
}

export interface SearchMissRequest {
  query_text: string;
  locale: Locale;
  result_count: number;
}
