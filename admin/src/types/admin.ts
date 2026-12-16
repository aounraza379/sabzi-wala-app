export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

// ---- Seller verification ----------------------------------------------------

export type VerificationQueueStatus =
  | "PENDING_VERIFICATION"
  | "ADDITIONAL_VERIFICATION_REQUIRED"
  | "ON_HOLD";

export const VERIFICATION_QUEUE_STATUSES: VerificationQueueStatus[] = [
  "PENDING_VERIFICATION",
  "ADDITIONAL_VERIFICATION_REQUIRED",
  "ON_HOLD",
];

export interface VerificationQueueItem {
  seller_id: string;
  user_id: string;
  shop_name_en: string;
  shop_name_ur: string;
  owner_full_name: string | null;
  city_id: string;
  area_id: string;
  verification_status: string;
  latest_request_id: string | null;
  latest_request_tier: string | null;
  latest_request_status: string | null;
  latest_request_created_at: string | null;
  seller_created_at: string;
}

export interface VerificationDocument {
  id: string;
  doc_type: string;
  mime_type: string;
  file_size_bytes: number;
  signed_url: string | null;
  expires_in_seconds: number;
  created_at: string;
}

export interface VerificationRequestDetail {
  id: string;
  seller_id: string;
  user_id: string;
  shop_name_en: string;
  shop_name_ur: string;
  owner_full_name: string | null;
  contact_phone: string | null;
  shop_address: string | null;
  seller_verification_status: string;
  verification_tier: string;
  status: string;
  request_reason: string | null;
  admin_notes: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  documents: VerificationDocument[];
}

export type VerificationDecision = "APPROVE" | "REJECT" | "REQUEST_ADDITIONAL" | "HOLD";

export const VERIFICATION_DECISIONS: VerificationDecision[] = [
  "APPROVE",
  "REJECT",
  "REQUEST_ADDITIONAL",
  "HOLD",
];

export interface VerificationDecisionBody {
  decision: VerificationDecision;
  reason?: string;
}

export interface VerificationDecisionResult {
  request_id: string;
  seller_id: string;
  request_status: string;
  seller_verification_status: string;
  reviewed_by: string;
  reviewed_at: string;
  audit_log_id: string;
}

// ---- Global product suggestions --------------------------------------------

export type GlobalUnitType = "kg" | "500g" | "250g" | "100g" | "dozen" | "piece" | "bundle";

export const GLOBAL_UNIT_TYPES: GlobalUnitType[] = [
  "kg",
  "500g",
  "250g",
  "100g",
  "dozen",
  "piece",
  "bundle",
];

export interface GlobalSuggestion {
  id: string;
  seller_id: string;
  source_listing_id: string | null;
  suggested_marketplace_category_id: string;
  suggested_name_en: string;
  suggested_name_ur: string;
  suggested_unit_type: string;
  notes: string | null;
  reference_image_path: string | null;
  status: string;
  approved_global_product_id: string | null;
  reviewed_by: string | null;
  review_notes: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export type SuggestionDecision = "APPROVE" | "REJECT";

export interface SuggestionDecisionBody {
  decision: SuggestionDecision;
  review_notes?: string;
  default_unit_type?: GlobalUnitType;
  canonical_name_en?: string;
  canonical_name_ur?: string;
  roman_urdu_aliases?: string;
}

export interface SuggestionDecisionResult {
  suggestion_id: string;
  status: string;
  approved_global_product_id: string | null;
  reviewed_by: string;
  reviewed_at: string;
  audit_log_id: string;
}

// ---- Moderation -------------------------------------------------------------

export type ListingModerationStatus = "ACTIVE" | "HIDDEN_BY_ADMIN" | "DELISTED_BY_ADMIN";
export type ReviewModerationStatus = "PUBLISHED" | "HIDDEN_BY_ADMIN";

export const LISTING_MODERATION_STATUSES: ListingModerationStatus[] = [
  "ACTIVE",
  "HIDDEN_BY_ADMIN",
  "DELISTED_BY_ADMIN",
];
export const REVIEW_MODERATION_STATUSES: ReviewModerationStatus[] = ["PUBLISHED", "HIDDEN_BY_ADMIN"];

export interface ModerationBody<S extends string> {
  moderation_status: S;
  reason: string;
}

export interface ListingModerationResult {
  listing_id: string;
  seller_id: string;
  moderation_status: string;
  moderation_reason: string | null;
  moderated_by: string;
  moderated_at: string;
  audit_log_id: string;
}

export interface ReviewModerationResult {
  review_id: string;
  seller_id: string;
  moderation_status: string;
  moderation_reason: string | null;
  seller_rating_count: number;
  seller_rating_sum: number;
  moderated_by: string;
  moderated_at: string;
  audit_log_id: string;
}
