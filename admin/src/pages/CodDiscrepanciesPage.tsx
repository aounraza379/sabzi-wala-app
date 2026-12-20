import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { EvidenceViewer } from "../components/DocumentViewer";
import {
  Empty,
  ErrorBanner,
  Loading,
  Pager,
  StatusBadge,
  ValidationBanner,
} from "../components/ui";
import {
  listCodDiscrepancies,
  MAX_PAGE_LIMIT,
  resolveCodDiscrepancy,
} from "../lib/adminApi";
import { MAX_REASON_LENGTH, validateCodDiscrepancyResolve } from "../lib/validation";
import {
  COD_DISCREPANCY_RESOLVE_VERDICTS,
  COD_DISCREPANCY_STATUSES,
  type AdminCodDiscrepancyItem,
  type CodDiscrepancyResolveBody,
  type CodDiscrepancyResolveResult,
  type CodDiscrepancyResolveVerdict,
  type PaginatedResponse,
} from "../types/admin";

export function CodDiscrepanciesPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [statusFilter, setStatusFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [queue, setQueue] = useState<PaginatedResponse<AdminCodDiscrepancyItem> | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [verdict, setVerdict] = useState<CodDiscrepancyResolveVerdict | "">("");
  const [adjustedCashPkr, setAdjustedCashPkr] = useState("");
  const [notes, setNotes] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [pending, setPending] = useState<CodDiscrepancyResolveBody | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [result, setResult] = useState<CodDiscrepancyResolveResult | null>(null);

  const seqRef = useRef(0);

  const loadDiscrepancies = useCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    setLoadError(null);
    try {
      const data = await listCodDiscrepancies(token, {
        status: statusFilter || undefined,
        limit: MAX_PAGE_LIMIT,
        offset,
      });
      if (seqRef.current !== seq) return;
      setQueue(data);
    } catch (err) {
      if (seqRef.current !== seq) return;
      setLoadError(err);
    } finally {
      if (seqRef.current === seq) setLoading(false);
    }
  }, [token, statusFilter, offset]);

  useEffect(() => {
    void loadDiscrepancies();
  }, [loadDiscrepancies]);

  const selected = queue?.items.find((item) => item.id === selectedId) ?? null;

  const selectDiscrepancy = (discrepancyId: string) => {
    setSelectedId(discrepancyId);
    setVerdict("");
    setAdjustedCashPkr("");
    setNotes("");
    setValidationError(null);
    setPending(null);
    setSubmitError(null);
    setResult(null);
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    const checked = validateCodDiscrepancyResolve({
      verdict,
      adminAdjustedCashPkr: adjustedCashPkr,
      notes,
    });
    if (!checked.ok) {
      setValidationError(checked.error);
      setPending(null);
      return;
    }
    setValidationError(null);
    setPending(checked.value);
  };

  const confirm = async () => {
    if (!pending || !selectedId) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const res = await resolveCodDiscrepancy(token, {
        discrepancyId: selectedId,
        body: pending,
      });
      setResult(res);
      setPending(null);
      setVerdict("");
      setAdjustedCashPkr("");
      setNotes("");
      void loadDiscrepancies();
    } catch (err) {
      setSubmitError(err);
      setPending(null);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">COD Discrepancies</h1>
        <p className="page-description">
          Resolve cash-on-delivery disputes when the cash amount reported by the customer does not
          match what the seller recorded.
        </p>
      </div>

      <div className="toolbar">
        <label className="form-label" htmlFor="cod-status-filter">
          Status
        </label>
        <select
          id="cod-status-filter"
          className="form-input"
          style={{ width: "auto" }}
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setOffset(0);
            setSelectedId(null);
          }}
        >
          <option value="">All</option>
          {COD_DISCREPANCY_STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadDiscrepancies()}
          disabled={loading}
        >
          Refresh
        </button>
      </div>

      <ErrorBanner error={loadError} />

      <div className="split-grid">
        <div className="card">
          <h2 className="section-title">Discrepancies queue</h2>
          {loading && !queue ? (
            <Loading />
          ) : !queue || queue.items.length === 0 ? (
            <Empty>No COD discrepancies match this filter.</Empty>
          ) : (
            <>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Expected vs Claimed</th>
                    <th>Reporter</th>
                    <th>Status</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {queue.items.map((item) => (
                    <tr
                      key={item.id}
                      className={selectedId === item.id ? "row-selected" : undefined}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{item.order_number}</div>
                        <div className="field-hint">{item.payment_status}</div>
                      </td>
                      <td>
                        PKR {item.expected_cash_pkr} / {item.claimed_cash_pkr}
                      </td>
                      <td>{item.reported_by_role}</td>
                      <td>
                        <StatusBadge status={item.status} />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => selectDiscrepancy(item.id)}
                        >
                          Inspect {item.order_number}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Pager
                total={queue.total}
                limit={queue.limit}
                offset={queue.offset}
                hasMore={queue.has_more}
                onChange={setOffset}
              />
            </>
          )}
        </div>

        <div className="card">
          {!selected ? (
            <Empty>Select a COD discrepancy from the list to inspect and resolve it.</Empty>
          ) : (
            <div>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <h2 className="section-title" style={{ margin: 0 }}>
                  {selected.order_number}
                </h2>
                <StatusBadge status={selected.status} />
              </div>

              <dl className="kv-list" style={{ marginTop: 12 }}>
                <dt>Discrepancy ID</dt>
                <dd>{selected.id}</dd>
                <dt>Reported by role</dt>
                <dd>{selected.reported_by_role}</dd>
                <dt>Expected cash</dt>
                <dd>PKR {selected.expected_cash_pkr}</dd>
                <dt>Claimed cash</dt>
                <dd>PKR {selected.claimed_cash_pkr}</dd>
                <dt>Order payment status</dt>
                <dd>{selected.payment_status}</dd>
                <dt>Description</dt>
                <dd>{selected.description}</dd>
                {selected.admin_adjusted_cash_pkr !== null && (
                  <>
                    <dt>Adjusted cash</dt>
                    <dd>PKR {selected.admin_adjusted_cash_pkr}</dd>
                  </>
                )}
              </dl>

              <h3 className="section-title" style={{ marginTop: 16 }}>
                Evidence files
              </h3>
              <EvidenceViewer
                evidenceFiles={selected.evidence_files}
                onRefresh={() => void loadDiscrepancies()}
              />

              {result && (
                <div className="alert alert-success" role="status" style={{ marginTop: 12 }}>
                  Discrepancy resolved: <strong>{result.status}</strong> · Payment status:{" "}
                  <strong>{result.order_payment_status}</strong> · Audit log:{" "}
                  <code>{result.audit_log_id}</code>
                </div>
              )}

              <form onSubmit={handleSubmit} style={{ marginTop: 16 }}>
                <h3 className="section-title">Resolve discrepancy</h3>
                <div className="radio-row" role="radiogroup" aria-label="Discrepancy verdict">
                  {COD_DISCREPANCY_RESOLVE_VERDICTS.map((v) => (
                    <label key={v} className="radio-chip">
                      <input
                        type="radio"
                        name="cod-verdict"
                        value={v}
                        checked={verdict === v}
                        onChange={() => {
                          setVerdict(v);
                          setPending(null);
                        }}
                      />
                      {v}
                    </label>
                  ))}
                </div>

                {verdict === "RESOLVED_ADJUSTED" && (
                  <div className="form-group" style={{ marginTop: 12 }}>
                    <label className="form-label" htmlFor="cod-adjusted-cash">
                      Adjusted cash (PKR)
                    </label>
                    <input
                      id="cod-adjusted-cash"
                      type="text"
                      inputMode="decimal"
                      className="form-input"
                      placeholder="e.g. 150.00"
                      value={adjustedCashPkr}
                      onChange={(e) => {
                        setAdjustedCashPkr(e.target.value);
                        setPending(null);
                      }}
                    />
                  </div>
                )}

                <div className="form-group" style={{ marginTop: 12 }}>
                  <label className="form-label" htmlFor="cod-notes">
                    Resolution notes (required)
                  </label>
                  <textarea
                    id="cod-notes"
                    className="form-input"
                    rows={3}
                    maxLength={MAX_REASON_LENGTH}
                    value={notes}
                    onChange={(e) => {
                      setNotes(e.target.value);
                      setPending(null);
                    }}
                  />
                </div>

                <ValidationBanner message={validationError} />
                <ErrorBanner error={submitError} />

                {pending ? (
                  <div className="confirm-box">
                    <p style={{ margin: "0 0 8px" }}>
                      Confirm <strong>{pending.verdict}</strong>
                      {pending.admin_adjusted_cash_pkr !== undefined
                        ? ` (PKR ${pending.admin_adjusted_cash_pkr})`
                        : ""}{" "}
                      for <strong>{selected.order_number}</strong>?
                    </p>
                    <div className="toolbar" style={{ marginBottom: 0 }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={submitting}
                        onClick={confirm}
                      >
                        {submitting ? "Saving…" : "Confirm resolution"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        disabled={submitting}
                        onClick={() => setPending(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <button type="submit" className="btn btn-primary">
                    Submit resolution
                  </button>
                )}
              </form>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
