import type {
  AccountModerationBody,
  AdminAreaCreateBody,
  AdminAreaUpdateBody,
  AdminCityCreateBody,
  AdminCityUpdateBody,
  AdminMarketplaceCategoryCreateBody,
  AdminMarketplaceCategoryUpdateBody,
  AdminUserCreateBody,
  CodDiscrepancyResolveBody,
  CodDiscrepancyResolveVerdict,
  ComplaintResolveBody,
  ComplaintResolveVerdict,
  FailedHandoverVerifyBody,
  FailedHandoverVerifyVerdict,
  GlobalUnitType,
  ModerationActionType,
  ModerationTriggerSource,
  PlatformSettings,
  PlatformSettingsUpdateBody,
  PrepCancelResolveBody,
  PrepCancelResolveDecision,
  SuggestionDecision,
  SuggestionDecisionBody,
  VerificationDecision,
  VerificationDecisionBody,
} from "../types/admin";
import { GLOBAL_UNIT_TYPES, SUPER_ADMIN_ONLY_MODERATION_ACTIONS } from "../types/admin";

export const MAX_REASON_LENGTH = 2000;
export const MAX_CANONICAL_NAME_LENGTH = 200;
export const MAX_ALIASES_LENGTH = 500;

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isUuid(value: string): boolean {
  return UUID_RE.test(value.trim());
}

export type ValidationResult<T> = { ok: true; value: T } | { ok: false; error: string };

export function validateVerificationDecision(input: {
  decision: VerificationDecision | "";
  reason: string;
}): ValidationResult<VerificationDecisionBody> {
  if (!input.decision) return { ok: false, error: "Choose a decision." };
  const reason = input.reason.trim();
  if (reason.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Reason must be at most ${MAX_REASON_LENGTH} characters.` };
  }
  if (input.decision !== "APPROVE" && !reason) {
    return { ok: false, error: "A reason is required unless you approve." };
  }
  const body: VerificationDecisionBody = { decision: input.decision };
  if (reason) body.reason = reason;
  return { ok: true, value: body };
}

export function parseAliases(raw: string): string {
  return raw
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part.length > 0)
    .join(", ");
}

export function validateSuggestionDecision(input: {
  decision: SuggestionDecision | "";
  reviewNotes: string;
  suggestedUnitType: string;
  defaultUnitType: GlobalUnitType | "";
  canonicalNameEn: string;
  canonicalNameUr: string;
  romanUrduAliases: string;
}): ValidationResult<SuggestionDecisionBody> {
  if (!input.decision) return { ok: false, error: "Choose a decision." };
  const notes = input.reviewNotes.trim();
  if (notes.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Review notes must be at most ${MAX_REASON_LENGTH} characters.` };
  }

  if (input.decision === "REJECT") {
    if (!notes) return { ok: false, error: "Review notes are required when rejecting." };
    return { ok: true, value: { decision: "REJECT", review_notes: notes } };
  }

  const body: SuggestionDecisionBody = { decision: "APPROVE" };
  if (notes) body.review_notes = notes;

  if (input.suggestedUnitType === "custom") {
    if (!input.defaultUnitType || !GLOBAL_UNIT_TYPES.includes(input.defaultUnitType)) {
      return {
        ok: false,
        error: "Choose a default unit type: the suggestion uses a custom unit.",
      };
    }
  }
  if (input.defaultUnitType) body.default_unit_type = input.defaultUnitType;

  const nameEn = input.canonicalNameEn.trim();
  const nameUr = input.canonicalNameUr.trim();
  if (nameEn.length > MAX_CANONICAL_NAME_LENGTH || nameUr.length > MAX_CANONICAL_NAME_LENGTH) {
    return {
      ok: false,
      error: `Canonical names must be at most ${MAX_CANONICAL_NAME_LENGTH} characters.`,
    };
  }
  if (nameEn) body.canonical_name_en = nameEn;
  if (nameUr) body.canonical_name_ur = nameUr;

  const aliases = parseAliases(input.romanUrduAliases);
  if (aliases.length > MAX_ALIASES_LENGTH) {
    return { ok: false, error: `Aliases must be at most ${MAX_ALIASES_LENGTH} characters.` };
  }
  if (aliases) body.roman_urdu_aliases = aliases;

  return { ok: true, value: body };
}

export function validateModeration<S extends string>(input: {
  id: string;
  status: S | "";
  reason: string;
  idLabel: string;
}): ValidationResult<{ id: string; body: { moderation_status: S; reason: string } }> {
  const id = input.id.trim();
  if (!isUuid(id)) return { ok: false, error: `${input.idLabel} must be a valid UUID.` };
  if (!input.status) return { ok: false, error: "Choose a moderation status." };
  const reason = input.reason.trim();
  if (!reason) return { ok: false, error: "A reason is required." };
  if (reason.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Reason must be at most ${MAX_REASON_LENGTH} characters.` };
  }
  return { ok: true, value: { id, body: { moderation_status: input.status, reason } } };
}

export const MAX_MONEY_PKR = 99999999.99;
const MONEY_RE = /^\d+(?:\.\d{1,2})?$/;

export function validatePrepCancelResolve(input: {
  decision: PrepCancelResolveDecision | "";
  reason: string;
}): ValidationResult<PrepCancelResolveBody> {
  if (!input.decision) return { ok: false, error: "Choose a decision." };
  const reason = input.reason.trim();
  if (!reason) return { ok: false, error: "A reason is required." };
  if (reason.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Reason must be at most ${MAX_REASON_LENGTH} characters.` };
  }
  return { ok: true, value: { decision: input.decision, reason } };
}

export function validateComplaintResolve(input: {
  verdict: ComplaintResolveVerdict | "";
  notes: string;
  issueFormalWarning: boolean;
}): ValidationResult<ComplaintResolveBody> {
  if (!input.verdict) return { ok: false, error: "Choose a verdict." };
  const notes = input.notes.trim();
  if (!notes) return { ok: false, error: "Resolution notes are required." };
  if (notes.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Notes must be at most ${MAX_REASON_LENGTH} characters.` };
  }
  return {
    ok: true,
    value: {
      verdict: input.verdict,
      notes,
      issue_formal_warning: Boolean(input.issueFormalWarning),
    },
  };
}

export function validateCodDiscrepancyResolve(input: {
  verdict: CodDiscrepancyResolveVerdict | "";
  adminAdjustedCashPkr: string;
  notes: string;
}): ValidationResult<CodDiscrepancyResolveBody> {
  if (!input.verdict) return { ok: false, error: "Choose a verdict." };
  const notes = input.notes.trim();
  if (!notes) return { ok: false, error: "Resolution notes are required." };
  if (notes.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Notes must be at most ${MAX_REASON_LENGTH} characters.` };
  }

  if (input.verdict === "RESOLVED_CONFIRMED") {
    return { ok: true, value: { verdict: input.verdict, notes } };
  }

  const rawCash = input.adminAdjustedCashPkr.trim();
  if (!rawCash) {
    return { ok: false, error: "Adjusted cash (PKR) is required for RESOLVED_ADJUSTED." };
  }
  if (!MONEY_RE.test(rawCash)) {
    return {
      ok: false,
      error: "Adjusted cash must be a non-negative amount with at most 2 decimal places.",
    };
  }
  const num = Number(rawCash);
  if (!Number.isFinite(num) || num < 0 || num > MAX_MONEY_PKR) {
    return {
      ok: false,
      error: `Adjusted cash must be between 0.00 and ${MAX_MONEY_PKR.toFixed(2)} PKR.`,
    };
  }
  const [whole, frac = ""] = rawCash.split(".");
  const formattedCash = `${String(Number(whole))}.${frac.padEnd(2, "0")}`;

  return {
    ok: true,
    value: {
      verdict: input.verdict,
      admin_adjusted_cash_pkr: formattedCash,
      notes,
    },
  };
}

export function validateFailedHandoverVerify(input: {
  verdict: FailedHandoverVerifyVerdict | "";
  notes: string;
}): ValidationResult<FailedHandoverVerifyBody> {
  if (!input.verdict) return { ok: false, error: "Choose a verdict." };
  const notes = input.notes.trim();
  if (notes.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Notes must be at most ${MAX_REASON_LENGTH} characters.` };
  }
  const body: FailedHandoverVerifyBody = { verdict: input.verdict };
  if (notes) body.notes = notes;
  return { ok: true, value: body };
}

// ---- M15: Account Moderation ------------------------------------------------

export function validateAccountModeration(input: {
  targetUserId: string;
  targetSellerId?: string;
  triggerSource: ModerationTriggerSource | "";
  actionType: ModerationActionType | "";
  durationDays?: string;
  reason: string;
  isSuperAdmin?: boolean;
}): ValidationResult<AccountModerationBody> {
  const targetUserId = input.targetUserId.trim();
  if (!isUuid(targetUserId)) {
    return { ok: false, error: "Target user ID must be a valid UUID." };
  }

  const rawSellerId = (input.targetSellerId ?? "").trim();
  if (rawSellerId && !isUuid(rawSellerId)) {
    return { ok: false, error: "Target seller ID must be a valid UUID." };
  }

  if (!input.triggerSource) {
    return { ok: false, error: "Choose a trigger source." };
  }
  if (!input.actionType) {
    return { ok: false, error: "Choose a moderation action." };
  }

  if (
    input.isSuperAdmin === false &&
    SUPER_ADMIN_ONLY_MODERATION_ACTIONS.includes(input.actionType)
  ) {
    return {
      ok: false,
      error: `${input.actionType} requires Super Admin privileges.`,
    };
  }

  const rawDuration = (input.durationDays ?? "").trim();
  let durationDays: number | undefined;
  if (input.actionType === "TEMP_CUSTOMER_RESTRICTION") {
    if (!/^\d+$/.test(rawDuration)) {
      return {
        ok: false,
        error: "Duration (days) must be an integer between 1 and 14 for TEMP_CUSTOMER_RESTRICTION.",
      };
    }
    const parsed = Number(rawDuration);
    if (parsed < 1 || parsed > 14) {
      return {
        ok: false,
        error: "Duration (days) must be between 1 and 14 for TEMP_CUSTOMER_RESTRICTION.",
      };
    }
    durationDays = parsed;
  } else if (rawDuration) {
    if (!/^\d+$/.test(rawDuration)) {
      return { ok: false, error: "Duration (days) must be a positive integer." };
    }
    const parsed = Number(rawDuration);
    if (parsed < 1 || parsed > 365) {
      return { ok: false, error: "Duration (days) must be between 1 and 365." };
    }
    durationDays = parsed;
  }

  const reason = input.reason.trim();
  if (!reason) {
    return { ok: false, error: "A reason is required." };
  }
  if (reason.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Reason must be at most ${MAX_REASON_LENGTH} characters.` };
  }

  const body: AccountModerationBody = {
    target_user_id: targetUserId,
    trigger_source: input.triggerSource,
    action_type: input.actionType,
    reason,
  };
  if (rawSellerId) body.target_seller_id = rawSellerId;
  if (durationDays !== undefined) body.duration_days = durationDays;
  return { ok: true, value: body };
}

// ---- M15: Admin Users -------------------------------------------------------

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function validateAdminUserCreate(input: {
  email: string;
  password: string;
  fullName: string;
}): ValidationResult<AdminUserCreateBody> {
  const email = input.email.trim().toLowerCase();
  if (email.length < 3 || email.length > 320 || !EMAIL_RE.test(email)) {
    return { ok: false, error: "Enter a valid email address." };
  }
  if (input.password.length < 8 || input.password.length > 128 || !input.password.trim()) {
    return { ok: false, error: "Password must be 8–128 non-blank characters." };
  }
  const fullName = input.fullName.trim();
  if (!fullName || fullName.length > 200) {
    return { ok: false, error: "Full name must be 1–200 characters." };
  }
  return {
    ok: true,
    value: { email, password: input.password, full_name: fullName },
  };
}

// ---- M15: Platform Settings -------------------------------------------------

const INT4_MIN = -2147483648;
const INT4_MAX = 2147483647;

function parseFixedDecimal(
  raw: string,
  label: string,
  opts: { maxDecimals: number; min: number; exclusiveMin?: boolean; max: number },
): ValidationResult<string> {
  const trimmed = raw.trim();
  const re = new RegExp(`^\\d+(?:\\.\\d{1,${opts.maxDecimals}})?$`);
  if (!re.test(trimmed)) {
    return {
      ok: false,
      error: `${label} must be a number with at most ${opts.maxDecimals} decimal places.`,
    };
  }
  const num = Number(trimmed);
  if (
    !Number.isFinite(num) ||
    (opts.exclusiveMin ? num <= opts.min : num < opts.min) ||
    num > opts.max
  ) {
    const minText = opts.exclusiveMin ? `> ${opts.min}` : `>= ${opts.min}`;
    return { ok: false, error: `${label} must be ${minText} and <= ${opts.max}.` };
  }
  return { ok: true, value: num.toFixed(opts.maxDecimals) };
}

function parseIntRange(
  raw: string,
  label: string,
  min: number,
  max: number,
): ValidationResult<number> {
  const trimmed = raw.trim();
  if (!/^-?\d+$/.test(trimmed)) {
    return { ok: false, error: `${label} must be an integer.` };
  }
  const num = Number(trimmed);
  if (!Number.isSafeInteger(num) || num < min || num > max) {
    return { ok: false, error: `${label} must be between ${min} and ${max}.` };
  }
  return { ok: true, value: num };
}

export interface PlatformSettingsFormInput {
  gps_snap_threshold_km?: string;
  pickup_default_radius_km?: string;
  pickup_city_cap_km?: string;
  weight_distance?: string;
  weight_rating?: string;
  weight_reliability?: string;
  rating_prior?: string;
  rating_smoothing_m?: string;
  reliability_prior?: string;
  reliability_smoothing_m?: string;
  default_commission_rate_bps?: string;
  default_platform_fee_pkr?: string;
  cod_new_user_cap_pkr?: string;
  cod_trusted_cap_pkr?: string;
  cod_watchlist_cap_pkr?: string;
  cod_trusted_min_orders?: string;
  cod_pickup_only_strikes?: string;
  cod_auto_restrict_strikes?: string;
  cod_auto_restrict_days?: string;
  reason?: string;
}

export function validatePlatformSettings(
  input: PlatformSettingsFormInput,
  initial?: PlatformSettings | null,
): ValidationResult<PlatformSettingsUpdateBody> {
  const body: PlatformSettingsUpdateBody = {};

  const decimalSpecs: Array<{
    key:
      | "gps_snap_threshold_km"
      | "pickup_default_radius_km"
      | "pickup_city_cap_km"
      | "weight_distance"
      | "weight_rating"
      | "weight_reliability"
      | "rating_prior"
      | "reliability_prior"
      | "default_platform_fee_pkr"
      | "cod_new_user_cap_pkr"
      | "cod_trusted_cap_pkr"
      | "cod_watchlist_cap_pkr";
    label: string;
    maxDecimals: number;
    min: number;
    exclusiveMin?: boolean;
    max: number;
  }> = [
    { key: "gps_snap_threshold_km", label: "GPS snap threshold (km)", maxDecimals: 2, min: 0, exclusiveMin: true, max: 999.99 },
    { key: "pickup_default_radius_km", label: "Pickup default radius (km)", maxDecimals: 2, min: 0, exclusiveMin: true, max: 999.99 },
    { key: "pickup_city_cap_km", label: "Pickup city cap (km)", maxDecimals: 2, min: 0, exclusiveMin: true, max: 999.99 },
    { key: "weight_distance", label: "Weight distance", maxDecimals: 3, min: 0, max: 1 },
    { key: "weight_rating", label: "Weight rating", maxDecimals: 3, min: 0, max: 1 },
    { key: "weight_reliability", label: "Weight reliability", maxDecimals: 3, min: 0, max: 1 },
    { key: "rating_prior", label: "Rating prior", maxDecimals: 2, min: 0, max: 5 },
    { key: "reliability_prior", label: "Reliability prior", maxDecimals: 3, min: 0, max: 1 },
    { key: "default_platform_fee_pkr", label: "Default platform fee (PKR)", maxDecimals: 2, min: 0, max: MAX_MONEY_PKR },
    { key: "cod_new_user_cap_pkr", label: "New buyer COD cap (PKR)", maxDecimals: 2, min: 0, exclusiveMin: true, max: MAX_MONEY_PKR },
    { key: "cod_trusted_cap_pkr", label: "Trusted buyer COD cap (PKR)", maxDecimals: 2, min: 0, exclusiveMin: true, max: MAX_MONEY_PKR },
    { key: "cod_watchlist_cap_pkr", label: "Watchlist COD cap (PKR)", maxDecimals: 2, min: 0, exclusiveMin: true, max: MAX_MONEY_PKR },
  ];

  const COD_DEFAULTS: Record<string, string | number> = {
    cod_new_user_cap_pkr: "2000.00",
    cod_trusted_cap_pkr: "10000.00",
    cod_watchlist_cap_pkr: "1500.00",
    cod_trusted_min_orders: 2,
    cod_pickup_only_strikes: 2,
    cod_auto_restrict_strikes: 3,
    cod_auto_restrict_days: 7,
  };

  const parsedDecimals: Partial<Record<string, string>> = {};
  for (const spec of decimalSpecs) {
    const raw = input[spec.key];
    if (raw === undefined) continue;
    const res = parseFixedDecimal(raw, spec.label, spec);
    if (!res.ok) return res;
    parsedDecimals[spec.key] = res.value;
    const initialVal = initial?.[spec.key] ?? (initial ? COD_DEFAULTS[spec.key] : undefined);
    if (!initial || initialVal === undefined || Number(res.value) !== Number(initialVal)) {
      body[spec.key] = res.value;
    }
  }

  const intSpecs: Array<{
    key:
      | "rating_smoothing_m"
      | "reliability_smoothing_m"
      | "default_commission_rate_bps"
      | "cod_trusted_min_orders"
      | "cod_pickup_only_strikes"
      | "cod_auto_restrict_strikes"
      | "cod_auto_restrict_days";
    label: string;
    min: number;
    max: number;
  }> = [
    { key: "rating_smoothing_m", label: "Rating smoothing (m)", min: 0, max: INT4_MAX },
    { key: "reliability_smoothing_m", label: "Reliability smoothing (m)", min: 0, max: INT4_MAX },
    { key: "default_commission_rate_bps", label: "Default commission rate (bps)", min: 0, max: 10000 },
    { key: "cod_trusted_min_orders", label: "Trusted buyer minimum orders", min: 1, max: INT4_MAX },
    { key: "cod_pickup_only_strikes", label: "Pickup-only strike threshold", min: 1, max: INT4_MAX },
    { key: "cod_auto_restrict_strikes", label: "Auto-restrict strike threshold", min: 1, max: INT4_MAX },
    { key: "cod_auto_restrict_days", label: "Auto-restrict duration (days)", min: 1, max: 14 },
  ];

  const parsedInts: Partial<Record<string, number>> = {};
  for (const spec of intSpecs) {
    const raw = input[spec.key];
    if (raw === undefined) continue;
    const res = parseIntRange(raw, spec.label, spec.min, spec.max);
    if (!res.ok) return res;
    parsedInts[spec.key] = res.value;
    const initialVal = initial?.[spec.key] ?? (initial ? COD_DEFAULTS[spec.key] : undefined);
    if (!initial || initialVal === undefined || res.value !== Number(initialVal)) {
      body[spec.key] = res.value;
    }
  }

  // Cross-field check: cod_auto_restrict_strikes >= cod_pickup_only_strikes
  const pickupStrikes = parsedInts.cod_pickup_only_strikes ?? initial?.cod_pickup_only_strikes;
  const autoRestrictStrikes =
    parsedInts.cod_auto_restrict_strikes ?? initial?.cod_auto_restrict_strikes;
  if (
    pickupStrikes !== undefined &&
    autoRestrictStrikes !== undefined &&
    autoRestrictStrikes < pickupStrikes
  ) {
    return {
      ok: false,
      error: "Auto-restrict strike threshold must be greater than or equal to pickup-only strike threshold.",
    };
  }

  // Check weight sum if any weight is present or all 3 are in form/initial
  const wDist =
    parsedDecimals.weight_distance ?? (initial ? initial.weight_distance : undefined);
  const wRat =
    parsedDecimals.weight_rating ?? (initial ? initial.weight_rating : undefined);
  const wRel =
    parsedDecimals.weight_reliability ?? (initial ? initial.weight_reliability : undefined);

  if (
    (body.weight_distance !== undefined ||
      body.weight_rating !== undefined ||
      body.weight_reliability !== undefined ||
      (parsedDecimals.weight_distance !== undefined &&
        parsedDecimals.weight_rating !== undefined &&
        parsedDecimals.weight_reliability !== undefined)) &&
    wDist !== undefined &&
    wRat !== undefined &&
    wRel !== undefined
  ) {
    const sum = Number(wDist) + Number(wRat) + Number(wRel);
    if (Math.abs(sum - 1.0) > 0.001) {
      return {
        ok: false,
        error: `Ranking weights must sum to 1.000 (currently ${sum.toFixed(3)}).`,
      };
    }
  }

  const reason = (input.reason ?? "").trim();
  if (reason.length > MAX_REASON_LENGTH) {
    return { ok: false, error: `Reason must be at most ${MAX_REASON_LENGTH} characters.` };
  }

  const mutableKeys = Object.keys(body);
  if (mutableKeys.length === 0) {
    return { ok: false, error: "At least one platform setting field must be provided." };
  }

  if (reason) body.reason = reason;
  return { ok: true, value: body };
}

// ---- M15: Taxonomy (Cities, Areas, Marketplace Categories) ------------------

const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

function parseCoordinate(raw: string, label: string, min: number, max: number): ValidationResult<number> {
  const trimmed = raw.trim();
  if (!trimmed) return { ok: false, error: `${label} is required.` };
  const num = Number(trimmed);
  if (!Number.isFinite(num) || num < min || num > max) {
    return { ok: false, error: `${label} must be between ${min} and ${max}.` };
  }
  return { ok: true, value: num };
}

export function validateCityForm(
  input:
    | {
        mode: "create";
        slug: string;
        nameEn: string;
        nameUr: string;
        timezone: string;
        centerLat: string;
        centerLng: string;
        isActive: boolean;
      }
    | {
        mode: "update";
        cityId: string;
        nameEn: string;
        nameUr: string;
        timezone: string;
        centerLat: string;
        centerLng: string;
        isActive?: boolean;
      },
): ValidationResult<AdminCityCreateBody | { cityId: string; body: AdminCityUpdateBody }> {
  if (input.mode === "create") {
    const slug = input.slug.trim().toLowerCase();
    if (!slug || slug.length > 100 || !SLUG_RE.test(slug)) {
      return { ok: false, error: "Slug must be lowercase alphanumeric and hyphens only." };
    }
    const nameEn = input.nameEn.trim();
    const nameUr = input.nameUr.trim();
    if (!nameEn || nameEn.length > 200 || !nameUr || nameUr.length > 200) {
      return { ok: false, error: "English and Urdu names are required (max 200 chars)." };
    }
    const tz = input.timezone.trim() || "Asia/Karachi";
    if (tz.length > 64) return { ok: false, error: "Timezone must be at most 64 characters." };
    const lat = parseCoordinate(input.centerLat, "Center latitude", -90, 90);
    if (!lat.ok) return lat;
    const lng = parseCoordinate(input.centerLng, "Center longitude", -180, 180);
    if (!lng.ok) return lng;
    return {
      ok: true,
      value: {
        slug,
        name_en: nameEn,
        name_ur: nameUr,
        timezone: tz,
        center_lat: lat.value,
        center_lng: lng.value,
        is_active: input.isActive,
      },
    };
  }

  const cityId = input.cityId.trim();
  if (!isUuid(cityId)) return { ok: false, error: "City ID must be a valid UUID." };
  const body: AdminCityUpdateBody = {};
  const nameEn = input.nameEn.trim();
  if (nameEn) {
    if (nameEn.length > 200) return { ok: false, error: "English name max 200 characters." };
    body.name_en = nameEn;
  }
  const nameUr = input.nameUr.trim();
  if (nameUr) {
    if (nameUr.length > 200) return { ok: false, error: "Urdu name max 200 characters." };
    body.name_ur = nameUr;
  }
  const tz = input.timezone.trim();
  if (tz) {
    if (tz.length > 64) return { ok: false, error: "Timezone max 64 characters." };
    body.timezone = tz;
  }
  if (input.centerLat.trim()) {
    const lat = parseCoordinate(input.centerLat, "Center latitude", -90, 90);
    if (!lat.ok) return lat;
    body.center_lat = lat.value;
  }
  if (input.centerLng.trim()) {
    const lng = parseCoordinate(input.centerLng, "Center longitude", -180, 180);
    if (!lng.ok) return lng;
    body.center_lng = lng.value;
  }
  if (input.isActive !== undefined) {
    body.is_active = input.isActive;
  }
  if (Object.keys(body).length === 0) {
    return { ok: false, error: "Provide at least one city field to update." };
  }
  return { ok: true, value: { cityId, body } };
}

export function validateAreaForm(
  input:
    | {
        mode: "create";
        cityId: string;
        nameEn: string;
        nameUr: string;
        centroidLat: string;
        centroidLng: string;
        isActive: boolean;
      }
    | {
        mode: "update";
        areaId: string;
        nameEn: string;
        nameUr: string;
        centroidLat: string;
        centroidLng: string;
        isActive?: boolean;
      },
): ValidationResult<AdminAreaCreateBody | { areaId: string; body: AdminAreaUpdateBody }> {
  if (input.mode === "create") {
    const cityId = input.cityId.trim();
    if (!isUuid(cityId)) return { ok: false, error: "City ID must be a valid UUID." };
    const nameEn = input.nameEn.trim();
    const nameUr = input.nameUr.trim();
    if (!nameEn || nameEn.length > 200 || !nameUr || nameUr.length > 200) {
      return { ok: false, error: "English and Urdu names are required (max 200 chars)." };
    }
    const lat = parseCoordinate(input.centroidLat, "Centroid latitude", -90, 90);
    if (!lat.ok) return lat;
    const lng = parseCoordinate(input.centroidLng, "Centroid longitude", -180, 180);
    if (!lng.ok) return lng;
    return {
      ok: true,
      value: {
        city_id: cityId,
        name_en: nameEn,
        name_ur: nameUr,
        centroid_lat: lat.value,
        centroid_lng: lng.value,
        is_active: input.isActive,
      },
    };
  }

  const areaId = input.areaId.trim();
  if (!isUuid(areaId)) return { ok: false, error: "Area ID must be a valid UUID." };
  const body: AdminAreaUpdateBody = {};
  const nameEn = input.nameEn.trim();
  if (nameEn) {
    if (nameEn.length > 200) return { ok: false, error: "English name max 200 characters." };
    body.name_en = nameEn;
  }
  const nameUr = input.nameUr.trim();
  if (nameUr) {
    if (nameUr.length > 200) return { ok: false, error: "Urdu name max 200 characters." };
    body.name_ur = nameUr;
  }
  if (input.centroidLat.trim()) {
    const lat = parseCoordinate(input.centroidLat, "Centroid latitude", -90, 90);
    if (!lat.ok) return lat;
    body.centroid_lat = lat.value;
  }
  if (input.centroidLng.trim()) {
    const lng = parseCoordinate(input.centroidLng, "Centroid longitude", -180, 180);
    if (!lng.ok) return lng;
    body.centroid_lng = lng.value;
  }
  if (input.isActive !== undefined) {
    body.is_active = input.isActive;
  }
  if (Object.keys(body).length === 0) {
    return { ok: false, error: "Provide at least one area field to update." };
  }
  return { ok: true, value: { areaId, body } };
}

export function validateCategoryForm(
  input:
    | {
        mode: "create";
        parentId: string;
        slug: string;
        nameEn: string;
        nameUr: string;
        displayOrder: string;
        isActive: boolean;
      }
    | {
        mode: "update";
        categoryId: string;
        parentId: string;
        nameEn: string;
        nameUr: string;
        displayOrder: string;
        isActive?: boolean;
      },
): ValidationResult<
  AdminMarketplaceCategoryCreateBody | { categoryId: string; body: AdminMarketplaceCategoryUpdateBody }
> {
  if (input.mode === "create") {
    const parentId = input.parentId.trim();
    if (parentId && !isUuid(parentId)) {
      return { ok: false, error: "Parent category ID must be a valid UUID." };
    }
    const slug = input.slug.trim().toLowerCase();
    if (!slug || slug.length > 100 || !SLUG_RE.test(slug)) {
      return { ok: false, error: "Slug must be lowercase alphanumeric and hyphens only." };
    }
    const nameEn = input.nameEn.trim();
    const nameUr = input.nameUr.trim();
    if (!nameEn || nameEn.length > 200 || !nameUr || nameUr.length > 200) {
      return { ok: false, error: "English and Urdu names are required (max 200 chars)." };
    }
    const rawOrder = input.displayOrder.trim() || "0";
    const order = parseIntRange(rawOrder, "Display order", INT4_MIN, INT4_MAX);
    if (!order.ok) return order;
    const body: AdminMarketplaceCategoryCreateBody = {
      slug,
      name_en: nameEn,
      name_ur: nameUr,
      display_order: order.value,
      is_active: input.isActive,
    };
    if (parentId) body.parent_id = parentId;
    return { ok: true, value: body };
  }

  const categoryId = input.categoryId.trim();
  if (!isUuid(categoryId)) return { ok: false, error: "Category ID must be a valid UUID." };
  const body: AdminMarketplaceCategoryUpdateBody = {};
  const parentId = input.parentId.trim();
  if (parentId) {
    if (!isUuid(parentId)) {
      return { ok: false, error: "Parent category ID must be a valid UUID." };
    }
    body.parent_id = parentId;
  }
  const nameEn = input.nameEn.trim();
  if (nameEn) {
    if (nameEn.length > 200) return { ok: false, error: "English name max 200 characters." };
    body.name_en = nameEn;
  }
  const nameUr = input.nameUr.trim();
  if (nameUr) {
    if (nameUr.length > 200) return { ok: false, error: "Urdu name max 200 characters." };
    body.name_ur = nameUr;
  }
  if (input.displayOrder.trim()) {
    const order = parseIntRange(input.displayOrder, "Display order", INT4_MIN, INT4_MAX);
    if (!order.ok) return order;
    body.display_order = order.value;
  }
  if (input.isActive !== undefined) {
    body.is_active = input.isActive;
  }
  if (Object.keys(body).length === 0) {
    return { ok: false, error: "Provide at least one category field to update." };
  }
  return { ok: true, value: { categoryId, body } };
}

// ---- M15: Audit Logs --------------------------------------------------------

export function validateAuditLogFilters(input: {
  actionType: string;
  targetEntityType: string;
  adminUserId: string;
}): ValidationResult<{
  actionType?: string;
  targetEntityType?: string;
  adminUserId?: string;
}> {
  const adminUserId = input.adminUserId.trim();
  if (adminUserId && !isUuid(adminUserId)) {
    return { ok: false, error: "Admin user ID filter must be a valid UUID." };
  }
  const actionType = input.actionType.trim();
  const targetEntityType = input.targetEntityType.trim();
  return {
    ok: true,
    value: {
      actionType: actionType || undefined,
      targetEntityType: targetEntityType || undefined,
      adminUserId: adminUserId || undefined,
    },
  };
}
