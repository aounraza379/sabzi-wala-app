import { describe, expect, it } from "vitest";
import {
  isUuid,
  parseAliases,
  validateCodDiscrepancyResolve,
  validateComplaintResolve,
  validateFailedHandoverVerify,
  validateModeration,
  validatePrepCancelResolve,
  validateSuggestionDecision,
  validateVerificationDecision,
} from "../lib/validation";

describe("isUuid", () => {
  it("accepts valid and rejects invalid", () => {
    expect(isUuid("11111111-1111-4111-8111-111111111111")).toBe(true);
    expect(isUuid("  11111111-1111-4111-8111-111111111111 ")).toBe(true);
    expect(isUuid("not-a-uuid")).toBe(false);
    expect(isUuid("")).toBe(false);
  });
});

describe("validateVerificationDecision", () => {
  it("requires a decision", () => {
    expect(validateVerificationDecision({ decision: "", reason: "" }).ok).toBe(false);
  });
  it("APPROVE needs no reason", () => {
    expect(validateVerificationDecision({ decision: "APPROVE", reason: "  " })).toEqual({
      ok: true,
      value: { decision: "APPROVE" },
    });
  });
  it.each(["REJECT", "REQUEST_ADDITIONAL", "HOLD"] as const)("%s requires a reason", (d) => {
    expect(validateVerificationDecision({ decision: d, reason: "   " }).ok).toBe(false);
    expect(validateVerificationDecision({ decision: d, reason: " bad photo " })).toEqual({
      ok: true,
      value: { decision: d, reason: "bad photo" },
    });
  });
  it("rejects reason over 2000 chars", () => {
    expect(validateVerificationDecision({ decision: "REJECT", reason: "x".repeat(2001) }).ok).toBe(false);
  });
});

describe("validateSuggestionDecision", () => {
  const base = {
    decision: "APPROVE" as const,
    reviewNotes: "",
    suggestedUnitType: "kg",
    defaultUnitType: "" as const,
    canonicalNameEn: "",
    canonicalNameUr: "",
    romanUrduAliases: "",
  };
  it("REJECT requires notes", () => {
    expect(validateSuggestionDecision({ ...base, decision: "REJECT" }).ok).toBe(false);
    expect(validateSuggestionDecision({ ...base, decision: "REJECT", reviewNotes: " dup " })).toEqual({
      ok: true,
      value: { decision: "REJECT", review_notes: "dup" },
    });
  });
  it("custom unit APPROVE requires default_unit_type", () => {
    expect(validateSuggestionDecision({ ...base, suggestedUnitType: "custom" }).ok).toBe(false);
    expect(
      validateSuggestionDecision({ ...base, suggestedUnitType: "custom", defaultUnitType: "dozen" }),
    ).toEqual({ ok: true, value: { decision: "APPROVE", default_unit_type: "dozen" } });
  });
  it("splits aliases on commas and trims", () => {
    expect(parseAliases(" aloo , , alu,  batata ")).toBe("aloo, alu, batata");
    const res = validateSuggestionDecision({ ...base, romanUrduAliases: " aloo , alu " });
    expect(res).toEqual({ ok: true, value: { decision: "APPROVE", roman_urdu_aliases: "aloo, alu" } });
  });
  it("enforces length limits", () => {
    expect(validateSuggestionDecision({ ...base, canonicalNameEn: "x".repeat(201) }).ok).toBe(false);
    expect(validateSuggestionDecision({ ...base, romanUrduAliases: "x".repeat(501) }).ok).toBe(false);
  });
});

describe("validateModeration", () => {
  const id = "11111111-1111-4111-8111-111111111111";
  it("blocks bad UUID, missing status, empty reason", () => {
    expect(validateModeration({ id: "abc", status: "ACTIVE", reason: "r", idLabel: "Listing ID" }).ok).toBe(false);
    expect(validateModeration({ id, status: "", reason: "r", idLabel: "Listing ID" }).ok).toBe(false);
    expect(validateModeration({ id, status: "ACTIVE", reason: "  ", idLabel: "Listing ID" }).ok).toBe(false);
  });
  it("returns trimmed body", () => {
    expect(
      validateModeration({ id: ` ${id} `, status: "HIDDEN_BY_ADMIN", reason: " spam ", idLabel: "x" }),
    ).toEqual({ ok: true, value: { id, body: { moderation_status: "HIDDEN_BY_ADMIN", reason: "spam" } } });
  });
});

describe("validatePrepCancelResolve", () => {
  it("requires decision and non-empty reason <= 2000", () => {
    expect(validatePrepCancelResolve({ decision: "", reason: "ok" }).ok).toBe(false);
    expect(validatePrepCancelResolve({ decision: "APPROVE_CANCEL", reason: "   " }).ok).toBe(false);
    expect(
      validatePrepCancelResolve({ decision: "DENY_CANCEL", reason: "x".repeat(2001) }).ok,
    ).toBe(false);
  });

  it("returns trimmed body", () => {
    expect(
      validatePrepCancelResolve({ decision: "APPROVE_CANCEL", reason: " seller agreed " }),
    ).toEqual({ ok: true, value: { decision: "APPROVE_CANCEL", reason: "seller agreed" } });
  });
});

describe("validateComplaintResolve", () => {
  it("requires verdict and non-empty notes", () => {
    expect(
      validateComplaintResolve({ verdict: "", notes: "ok", issueFormalWarning: false }).ok,
    ).toBe(false);
    expect(
      validateComplaintResolve({
        verdict: "RESOLVED_DISMISSED",
        notes: "   ",
        issueFormalWarning: false,
      }).ok,
    ).toBe(false);
  });

  it("returns trimmed notes and issue_formal_warning", () => {
    expect(
      validateComplaintResolve({
        verdict: "RESOLVED_SELLER_HOLD",
        notes: " repeated quality issue ",
        issueFormalWarning: true,
      }),
    ).toEqual({
      ok: true,
      value: {
        verdict: "RESOLVED_SELLER_HOLD",
        notes: "repeated quality issue",
        issue_formal_warning: true,
      },
    });
  });
});

describe("validateCodDiscrepancyResolve", () => {
  it("omits admin_adjusted_cash_pkr for RESOLVED_CONFIRMED even if input has text", () => {
    const res = validateCodDiscrepancyResolve({
      verdict: "RESOLVED_CONFIRMED",
      adminAdjustedCashPkr: "",
      notes: " exact amount confirmed ",
    });
    expect(res).toEqual({
      ok: true,
      value: { verdict: "RESOLVED_CONFIRMED", notes: "exact amount confirmed" },
    });
    if (res.ok) {
      expect("admin_adjusted_cash_pkr" in res.value).toBe(false);
    }
  });

  it("validates and formats admin_adjusted_cash_pkr as 2dp string for RESOLVED_ADJUSTED", () => {
    expect(
      validateCodDiscrepancyResolve({
        verdict: "RESOLVED_ADJUSTED",
        adminAdjustedCashPkr: "",
        notes: "ok",
      }).ok,
    ).toBe(false);
    expect(
      validateCodDiscrepancyResolve({
        verdict: "RESOLVED_ADJUSTED",
        adminAdjustedCashPkr: "-5",
        notes: "ok",
      }).ok,
    ).toBe(false);
    expect(
      validateCodDiscrepancyResolve({
        verdict: "RESOLVED_ADJUSTED",
        adminAdjustedCashPkr: "150.123",
        notes: "ok",
      }).ok,
    ).toBe(false);
    expect(
      validateCodDiscrepancyResolve({
        verdict: "RESOLVED_ADJUSTED",
        adminAdjustedCashPkr: "100000000.00",
        notes: "ok",
      }).ok,
    ).toBe(false);
    expect(
      validateCodDiscrepancyResolve({
        verdict: "RESOLVED_ADJUSTED",
        adminAdjustedCashPkr: "1e2",
        notes: "ok",
      }).ok,
    ).toBe(false);

    expect(
      validateCodDiscrepancyResolve({
        verdict: "RESOLVED_ADJUSTED",
        adminAdjustedCashPkr: " 150 ",
        notes: " adjusted ",
      }),
    ).toEqual({
      ok: true,
      value: {
        verdict: "RESOLVED_ADJUSTED",
        admin_adjusted_cash_pkr: "150.00",
        notes: "adjusted",
      },
    });

    expect(
      validateCodDiscrepancyResolve({
        verdict: "RESOLVED_ADJUSTED",
        adminAdjustedCashPkr: "0.5",
        notes: "ok",
      }),
    ).toEqual({
      ok: true,
      value: {
        verdict: "RESOLVED_ADJUSTED",
        admin_adjusted_cash_pkr: "0.50",
        notes: "ok",
      },
    });
  });
});

describe("validateFailedHandoverVerify", () => {
  it("requires verdict and omits empty notes", () => {
    expect(validateFailedHandoverVerify({ verdict: "", notes: "" }).ok).toBe(false);
    expect(validateFailedHandoverVerify({ verdict: "DISMISSED", notes: "   " })).toEqual({
      ok: true,
      value: { verdict: "DISMISSED" },
    });
    expect(
      validateFailedHandoverVerify({
        verdict: "VERIFIED_CUSTOMER_CAUSED",
        notes: " gate locked ",
      }),
    ).toEqual({
      ok: true,
      value: { verdict: "VERIFIED_CUSTOMER_CAUSED", notes: "gate locked" },
    });
  });
});
