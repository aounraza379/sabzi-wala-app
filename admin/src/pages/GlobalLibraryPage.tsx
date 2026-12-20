import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { Empty, ErrorBanner, Loading, Pager, StatusBadge, ValidationBanner } from "../components/ui";
import { decideSuggestion, listGlobalSuggestions, MAX_PAGE_LIMIT } from "../lib/adminApi";
import {
  MAX_ALIASES_LENGTH,
  MAX_CANONICAL_NAME_LENGTH,
  MAX_REASON_LENGTH,
  validateSuggestionDecision,
} from "../lib/validation";
import {
  GLOBAL_UNIT_TYPES,
  type GlobalSuggestion,
  type GlobalUnitType,
  type PaginatedResponse,
  type SuggestionDecision,
  type SuggestionDecisionResult,
} from "../types/admin";

function SuggestionCard({
  suggestion,
  token,
  onDecided,
}: {
  suggestion: GlobalSuggestion;
  token: string;
  onDecided: () => void;
}) {
  const [decision, setDecision] = useState<SuggestionDecision | "">("");
  const [reviewNotes, setReviewNotes] = useState("");
  const [defaultUnit, setDefaultUnit] = useState<GlobalUnitType | "">("");
  const [nameEn, setNameEn] = useState("");
  const [nameUr, setNameUr] = useState("");
  const [aliases, setAliases] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<SuggestionDecisionResult | null>(null);

  const isCustom = suggestion.suggested_unit_type === "custom";
  const id = suggestion.id;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    const checked = validateSuggestionDecision({
      decision,
      reviewNotes,
      suggestedUnitType: suggestion.suggested_unit_type,
      defaultUnitType: defaultUnit,
      canonicalNameEn: nameEn,
      canonicalNameUr: nameUr,
      romanUrduAliases: aliases,
    });
    if (!checked.ok) {
      setValidationError(checked.error);
      return;
    }
    setValidationError(null);
    setSubmitting(true);
    try {
      const res = await decideSuggestion(token, { suggestionId: id, body: checked.value });
      setResult(res);
      onDecided();
    } catch (err) {
      setSubmitError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card" style={{ marginBottom: 16 }} data-testid={`suggestion-${id}`}>
      <h2 style={{ marginTop: 0 }}>
        {suggestion.suggested_name_en} / {suggestion.suggested_name_ur}
      </h2>
      <dl>
        <dt>Suggested unit</dt>
        <dd>{suggestion.suggested_unit_type}</dd>
        <dt>Status</dt>
        <dd>
          <StatusBadge status={suggestion.status} />
        </dd>
        <dt>Notes</dt>
        <dd>{suggestion.notes ?? "—"}</dd>
        <dt>Reference image path</dt>
        <dd>{suggestion.reference_image_path ?? "—"}</dd>
        <dt>Seller ID</dt>
        <dd>{suggestion.seller_id}</dd>
      </dl>

      {result && (
        <div className="alert alert-success" role="status">
          <div>Suggestion {result.status}.</div>
          {result.approved_global_product_id && (
            <div>Global product ID: {result.approved_global_product_id}</div>
          )}
          <div>Audit log ID: {result.audit_log_id}</div>
        </div>
      )}
      <ErrorBanner error={submitError} />
      <ValidationBanner message={validationError} />

      {!result && (
        <form onSubmit={(e) => void submit(e)} noValidate>
          <fieldset className="form-group" style={{ border: 0, padding: 0 }}>
            <legend className="form-label">Decision</legend>
            {(["APPROVE", "REJECT"] as SuggestionDecision[]).map((d) => (
              <label key={d} style={{ marginRight: 16 }}>
                <input
                  type="radio"
                  name={`decision-${id}`}
                  value={d}
                  checked={decision === d}
                  onChange={() => setDecision(d)}
                />{" "}
                {d}
              </label>
            ))}
          </fieldset>

          <div className="form-group">
            <label className="form-label" htmlFor={`notes-${id}`}>
              Review notes {decision === "REJECT" ? "(required)" : "(optional)"}
            </label>
            <textarea
              id={`notes-${id}`}
              className="form-input"
              rows={2}
              maxLength={MAX_REASON_LENGTH}
              value={reviewNotes}
              onChange={(e) => setReviewNotes(e.target.value)}
            />
          </div>

          {decision === "APPROVE" && (
            <>
              {isCustom && (
                <div className="form-group">
                  <label className="form-label" htmlFor={`unit-${id}`}>
                    Default unit type
                  </label>
                  <select
                    id={`unit-${id}`}
                    className="form-input"
                    value={defaultUnit}
                    onChange={(e) => setDefaultUnit(e.target.value as GlobalUnitType | "")}
                  >
                    <option value="">Select unit…</option>
                    {GLOBAL_UNIT_TYPES.map((u) => (
                      <option key={u} value={u}>
                        {u}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <div className="form-group">
                <label className="form-label" htmlFor={`name-en-${id}`}>
                  Canonical name (English)
                </label>
                <input
                  id={`name-en-${id}`}
                  className="form-input"
                  maxLength={MAX_CANONICAL_NAME_LENGTH}
                  value={nameEn}
                  onChange={(e) => setNameEn(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor={`name-ur-${id}`}>
                  Canonical name (Urdu)
                </label>
                <input
                  id={`name-ur-${id}`}
                  className="form-input"
                  maxLength={MAX_CANONICAL_NAME_LENGTH}
                  value={nameUr}
                  onChange={(e) => setNameUr(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor={`aliases-${id}`}>
                  Roman Urdu aliases (comma separated)
                </label>
                <input
                  id={`aliases-${id}`}
                  className="form-input"
                  maxLength={MAX_ALIASES_LENGTH}
                  value={aliases}
                  onChange={(e) => setAliases(e.target.value)}
                />
              </div>
            </>
          )}

          <button type="submit" className="btn btn-primary" disabled={submitting}>
            Submit decision
          </button>
        </form>
      )}
    </div>
  );
}

export function GlobalLibraryPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<PaginatedResponse<GlobalSuggestion> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const seqRef = useRef(0);

  const load = useCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await listGlobalSuggestions(token, {
        status: "PENDING",
        limit: MAX_PAGE_LIMIT,
        offset,
      });
      if (seqRef.current !== seq) return;
      setData(res);
    } catch (err) {
      if (seqRef.current !== seq) return;
      setError(err);
    } finally {
      if (seqRef.current === seq) setLoading(false);
    }
  }, [token, offset]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Global Library</h1>
        <p className="page-description">
          Master list of standard vegetables so sellers can import items with consistent names and
          customers can compare prices across shops.
        </p>
      </div>

      <ErrorBanner error={error} />
      {loading && !data && <Loading label="Loading suggestions…" />}
      {data && data.items.length === 0 && !loading && <Empty>No pending suggestions.</Empty>}
      {data?.items.map((s) => (
        <SuggestionCard key={s.id} suggestion={s} token={token} onDecided={() => undefined} />
      ))}
      {data && (
        <Pager
          total={data.total}
          limit={data.limit}
          offset={data.offset}
          hasMore={data.has_more}
          onChange={setOffset}
        />
      )}
      <div className="inline-actions" style={{ marginTop: 12 }}>
        <button type="button" className="btn btn-secondary" onClick={() => void load()}>
          Reload suggestions
        </button>
      </div>
    </section>
  );
}
