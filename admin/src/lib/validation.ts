import type {
  CodDiscrepancyResolveBody,
  CodDiscrepancyResolveVerdict,
  ComplaintResolveBody,
  ComplaintResolveVerdict,
  FailedHandoverVerifyBody,
  FailedHandoverVerifyVerdict,
  GlobalUnitType,
  PrepCancelResolveBody,
  PrepCancelResolveDecision,
  SuggestionDecision,
  SuggestionDecisionBody,
  VerificationDecision,
  VerificationDecisionBody,
} from "../types/admin";
import { GLOBAL_UNIT_TYPES } from "../types/admin";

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
