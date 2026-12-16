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

// ---- M14: Prep-cancel escalations ------------------------------------------

export interface OrderEscalationItem {
  order_id: string;
  order_number: string;
  customer_id: string;
  seller_id: string;
  fulfilment_type: string;
  order_status: string;
  prep_cancel_origin_state: string | null;
  prep_cancel_requested_at: string | null;
  total_cod_due_pkr: string;
  sla_deadline_at: string | null;
  created_at: string;
}

export type PrepCancelResolveDecision = "APPROVE_CANCEL" | "DENY_CANCEL";

export const PREP_CANCEL_RESOLVE_DECISIONS: PrepCancelResolveDecision[] = [
  "APPROVE_CANCEL",
  "DENY_CANCEL",
];

export interface PrepCancelResolveBody {
  decision: PrepCancelResolveDecision;
  reason: string;
}

export interface PrepCancelResolveResult {
  order_id: string;
  order_status: string;
  payment_status: string;
  delivery_status: string;
  cancellation_reason_code: string | null;
  stock_restored: boolean;
  paused_seconds_added: number;
  audit_log_id: string;
}

// ---- M14: Shared dispute evidence -------------------------------------------

export interface AdminEvidenceLinkItem {
  id: string;
  uploaded_by: string;
  storage_path?: string;
  mime_type: string;
  file_size_bytes: number;
  signed_url: string | null;
  expires_in_seconds: number;
  created_at: string;
}

// ---- M14: Complaints --------------------------------------------------------

export type ComplaintStatus =
  | "OPEN"
  | "UNDER_ADMIN_REVIEW"
  | "RESOLVED_DISMISSED"
  | "RESOLVED_SELLER_REMEDY"
  | "RESOLVED_SELLER_HOLD";

export const COMPLAINT_STATUSES: ComplaintStatus[] = [
  "OPEN",
  "UNDER_ADMIN_REVIEW",
  "RESOLVED_DISMISSED",
  "RESOLVED_SELLER_REMEDY",
  "RESOLVED_SELLER_HOLD",
];

export interface AdminComplaintItem {
  id: string;
  order_id: string;
  order_number: string;
  order_status: string;
  total_cod_due_pkr: string;
  customer_id: string;
  seller_id: string;
  complaint_type: string;
  description: string;
  seller_response: string | null;
  status: string;
  admin_verdict_notes: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
  evidence_files: AdminEvidenceLinkItem[];
}

export type ComplaintResolveVerdict =
  | "RESOLVED_DISMISSED"
  | "RESOLVED_SELLER_REMEDY"
  | "RESOLVED_SELLER_HOLD";

export const COMPLAINT_RESOLVE_VERDICTS: ComplaintResolveVerdict[] = [
  "RESOLVED_DISMISSED",
  "RESOLVED_SELLER_REMEDY",
  "RESOLVED_SELLER_HOLD",
];

export interface ComplaintResolveBody {
  verdict: ComplaintResolveVerdict;
  notes: string;
  issue_formal_warning?: boolean;
}

export interface ComplaintResolveResult {
  complaint_id: string;
  order_id: string;
  status: string;
  order_complaint_open: boolean;
  seller_verification_status: string;
  moderation_action_id: string | null;
  resolved_by: string;
  resolved_at: string;
  audit_log_id: string;
}

// ---- M14: COD discrepancies -------------------------------------------------

export type CodDiscrepancyStatus =
  | "DISCREPANCY_REPORTED"
  | "UNDER_ADMIN_INVESTIGATION"
  | "RESOLVED_ADJUSTED"
  | "RESOLVED_CONFIRMED";

export const COD_DISCREPANCY_STATUSES: CodDiscrepancyStatus[] = [
  "DISCREPANCY_REPORTED",
  "UNDER_ADMIN_INVESTIGATION",
  "RESOLVED_ADJUSTED",
  "RESOLVED_CONFIRMED",
];

export interface AdminCodDiscrepancyItem {
  id: string;
  order_id: string;
  order_number: string;
  order_status: string;
  payment_status: string;
  customer_id: string;
  seller_id: string;
  reported_by: string;
  reported_by_role: string;
  expected_cash_pkr: string;
  claimed_cash_pkr: string;
  description: string;
  status: string;
  admin_adjusted_cash_pkr: string | null;
  admin_verdict_notes: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
  evidence_files: AdminEvidenceLinkItem[];
}

export type CodDiscrepancyResolveVerdict = "RESOLVED_ADJUSTED" | "RESOLVED_CONFIRMED";

export const COD_DISCREPANCY_RESOLVE_VERDICTS: CodDiscrepancyResolveVerdict[] = [
  "RESOLVED_ADJUSTED",
  "RESOLVED_CONFIRMED",
];

export interface CodDiscrepancyResolveBody {
  verdict: CodDiscrepancyResolveVerdict;
  admin_adjusted_cash_pkr?: string;
  notes: string;
}

export interface CodDiscrepancyResolveResult {
  discrepancy_id: string;
  order_id: string;
  status: string;
  order_payment_status: string;
  collected_cash_pkr: string | null;
  admin_adjusted_cash_pkr: string | null;
  resolved_by: string;
  resolved_at: string;
  audit_log_id: string;
}

// ---- M14: Failed handovers (OP-09) ------------------------------------------

export interface PendingFailedHandoverItem {
  order_id: string;
  order_number: string;
  customer_id: string;
  seller_id: string;
  fulfilment_type: string;
  total_cod_due_pkr: string;
  failed_handover_at: string | null;
  failed_handover_reason: string | null;
  failed_handover_evidence_note: string | null;
  failed_handover_image_path?: string | null;
  failed_handover_image_signed_url: string | null;
  failed_handover_admin_status: string;
  created_at: string;
}

export type FailedHandoverVerifyVerdict = "VERIFIED_CUSTOMER_CAUSED" | "DISMISSED";

export const FAILED_HANDOVER_VERIFY_VERDICTS: FailedHandoverVerifyVerdict[] = [
  "VERIFIED_CUSTOMER_CAUSED",
  "DISMISSED",
];

export interface FailedHandoverVerifyBody {
  verdict: FailedHandoverVerifyVerdict;
  notes?: string;
}

export interface FailedHandoverVerifyResult {
  order_id: string;
  customer_id: string;
  failed_handover_admin_status: string;
  rolling_30d_verified_count: number;
  failed_handover_review_needed: boolean;
  verified_by: string;
  verified_at: string;
  audit_log_id: string;
}
