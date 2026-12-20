import { useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ErrorBanner, ValidationBanner } from "../components/ui";
import { createAccountModeration, moderateListing, moderateReview } from "../lib/adminApi";
import {
  MAX_REASON_LENGTH,
  validateAccountModeration,
  validateModeration,
} from "../lib/validation";
import {
  ALL_MODERATION_ACTIONS,
  LISTING_MODERATION_STATUSES,
  MODERATION_TRIGGER_SOURCES,
  OPERATIONAL_ADMIN_MODERATION_ACTIONS,
  REVIEW_MODERATION_STATUSES,
  type AccountModerationResult,
  type ListingModerationResult,
  type ModerationActionType,
  type ModerationTriggerSource,
  type ReviewModerationResult,
} from "../types/admin";

interface CardProps<S extends string, R> {
  kind: "listing" | "review";
  title: string;
  idLabel: string;
  statuses: S[];
  token: string;
  run: (token: string, id: string, body: { moderation_status: S; reason: string }) => Promise<R>;
  renderResult: (result: R) => string[];
}

function ModerationCard<S extends string, R>(props: CardProps<S, R>) {
  const { kind, title, idLabel, statuses, token, run, renderResult } = props;
  const [id, setId] = useState("");
  const [status, setStatus] = useState<S | "">("");
  const [reason, setReason] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<R | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setResult(null);
    const checked = validateModeration<S>({ id, status, reason, idLabel });
    if (!checked.ok) {
      setValidationError(checked.error);
      return;
    }
    setValidationError(null);
    setSubmitting(true);
    try {
      const res = await run(token, checked.value.id, checked.value.body);
      setResult(res);
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>{title}</h2>
      <ErrorBanner error={error} />
      <ValidationBanner message={validationError} />
      {result && (
        <div className="alert alert-success" role="status">
          {renderResult(result).map((line) => (
            <div key={line}>{line}</div>
          ))}
        </div>
      )}
      <form onSubmit={(e) => void submit(e)} noValidate>
        <div className="form-group">
          <label className="form-label" htmlFor={`${kind}-id`}>
            {idLabel}
          </label>
          <input
            id={`${kind}-id`}
            className="form-input"
            value={id}
            onChange={(e) => setId(e.target.value)}
            placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
          />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor={`${kind}-status`}>
            New {kind} status
          </label>
          <select
            id={`${kind}-status`}
            className="form-input"
            value={status}
            onChange={(e) => setStatus(e.target.value as S | "")}
          >
            <option value="">Select status…</option>
            {statuses.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor={`${kind}-reason`}>
            Reason ({kind}) (required)
          </label>
          <textarea
            id={`${kind}-reason`}
            className="form-input"
            rows={3}
            maxLength={MAX_REASON_LENGTH}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className="field-hint">
            {reason.length}/{MAX_REASON_LENGTH}
          </div>
        </div>
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          Apply {kind} moderation
        </button>
      </form>
    </div>
  );
}

function AccountModerationCard({
  token,
  isSuperAdmin,
}: {
  token: string;
  isSuperAdmin: boolean;
}) {
  const [targetUserId, setTargetUserId] = useState("");
  const [targetSellerId, setTargetSellerId] = useState("");
  const [triggerSource, setTriggerSource] = useState<ModerationTriggerSource>("MANUAL");
  const [actionType, setActionType] = useState<ModerationActionType | "">("");
  const [durationDays, setDurationDays] = useState("");
  const [reason, setReason] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<AccountModerationResult | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const allowedActions = isSuperAdmin
    ? ALL_MODERATION_ACTIONS
    : OPERATIONAL_ADMIN_MODERATION_ACTIONS;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setResult(null);
    const checked = validateAccountModeration({
      targetUserId,
      targetSellerId,
      triggerSource,
      actionType,
      durationDays,
      reason,
      isSuperAdmin,
    });
    if (!checked.ok) {
      setValidationError(checked.error);
      return;
    }
    setValidationError(null);
    setSubmitting(true);
    try {
      const res = await createAccountModeration(token, { body: checked.value });
      setResult(res);
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <h2 style={{ marginTop: 0 }}>Account moderation</h2>
      <p style={{ color: "var(--sw-text-muted)", marginTop: 0 }}>
        Issue warnings, temporary restrictions/holds, reinstatements
        {isSuperAdmin ? ", indefinite suspensions, or permanent bans" : ""}.
      </p>
      <ErrorBanner error={error} />
      <ValidationBanner message={validationError} />
      {result && (
        <div className="alert alert-success" role="status">
          <div>Account moderation action applied.</div>
          <div>Action: {result.action_type}</div>
          <div>Action ID: {result.id}</div>
          {result.expires_at && <div>Expires at: {result.expires_at}</div>}
          <div>Audit log ID: {result.audit_log_id}</div>
        </div>
      )}
      <form onSubmit={(e) => void submit(e)} noValidate>
        <div className="split-grid">
          <div className="form-group">
            <label className="form-label" htmlFor="acct-target-user-id">
              Target User ID
            </label>
            <input
              id="acct-target-user-id"
              className="form-input"
              value={targetUserId}
              onChange={(e) => setTargetUserId(e.target.value)}
              placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="acct-target-seller-id">
              Target Seller ID (optional)
            </label>
            <input
              id="acct-target-seller-id"
              className="form-input"
              value={targetSellerId}
              onChange={(e) => setTargetSellerId(e.target.value)}
              placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
            />
          </div>
        </div>

        <div className="split-grid">
          <div className="form-group">
            <label className="form-label" htmlFor="acct-trigger-source">
              Trigger source
            </label>
            <select
              id="acct-trigger-source"
              className="form-input"
              value={triggerSource}
              onChange={(e) => setTriggerSource(e.target.value as ModerationTriggerSource)}
            >
              {MODERATION_TRIGGER_SOURCES.map((src) => (
                <option key={src} value={src}>
                  {src}
                </option>
              ))}
            </select>
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="acct-action-type">
              Moderation action
            </label>
            <select
              id="acct-action-type"
              className="form-input"
              value={actionType}
              onChange={(e) => setActionType(e.target.value as ModerationActionType | "")}
            >
              <option value="">Select action…</option>
              {allowedActions.map((act) => (
                <option key={act} value={act}>
                  {act}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="acct-duration-days">
            Duration (days)
          </label>
          <input
            id="acct-duration-days"
            type="number"
            min={1}
            max={actionType === "TEMP_CUSTOMER_RESTRICTION" ? 14 : 365}
            className="form-input"
            value={durationDays}
            onChange={(e) => setDurationDays(e.target.value)}
            placeholder="1–14 for TEMP_CUSTOMER_RESTRICTION"
          />
          <div className="field-hint">
            Required (1–14 days) for TEMP_CUSTOMER_RESTRICTION; optional (1–365) otherwise.
          </div>
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="acct-reason">
            Reason (account) (required)
          </label>
          <textarea
            id="acct-reason"
            className="form-input"
            rows={3}
            maxLength={MAX_REASON_LENGTH}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className="field-hint">
            {reason.length}/{MAX_REASON_LENGTH}
          </div>
        </div>

        <button type="submit" className="btn btn-primary" disabled={submitting}>
          Apply account moderation
        </button>
      </form>
    </div>
  );
}

export function ModerationPage() {
  const { session, isSuperAdmin } = useAuth();
  const token = session?.access_token ?? "";

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Listing &amp; Review Moderation</h1>
        <p className="page-description">
          Hide or restore inappropriate product listings, remove abusive customer reviews, or
          restrict misbehaving accounts. Every action is permanently recorded.
        </p>
      </div>
      <div className="split-grid">
        <ModerationCard<
          (typeof LISTING_MODERATION_STATUSES)[number],
          ListingModerationResult
        >
          kind="listing"
          title="Moderate listing"
          idLabel="Listing ID"
          statuses={LISTING_MODERATION_STATUSES}
          token={token}
          run={(t, listingId, body) => moderateListing(t, { listingId, body })}
          renderResult={(r) => [
            "Listing moderation applied.",
            `Status: ${r.moderation_status}`,
            `Audit log ID: ${r.audit_log_id}`,
          ]}
        />
        <ModerationCard<(typeof REVIEW_MODERATION_STATUSES)[number], ReviewModerationResult>
          kind="review"
          title="Moderate review"
          idLabel="Review ID"
          statuses={REVIEW_MODERATION_STATUSES}
          token={token}
          run={(t, reviewId, body) => moderateReview(t, { reviewId, body })}
          renderResult={(r) => [
            "Review moderation applied.",
            `Status: ${r.moderation_status}`,
            `Seller rating count: ${r.seller_rating_count}`,
            `Audit log ID: ${r.audit_log_id}`,
          ]}
        />
      </div>
      <AccountModerationCard token={token} isSuperAdmin={isSuperAdmin} />
    </section>
  );
}
