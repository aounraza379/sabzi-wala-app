import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { SignedImagePreview } from "../components/DocumentViewer";
import {
  Empty,
  ErrorBanner,
  Loading,
  Pager,
  StatusBadge,
  ValidationBanner,
} from "../components/ui";
import {
  listPendingFailedHandovers,
  MAX_PAGE_LIMIT,
  verifyFailedHandover,
} from "../lib/adminApi";
import { MAX_REASON_LENGTH, validateFailedHandoverVerify } from "../lib/validation";
import {
  FAILED_HANDOVER_VERIFY_VERDICTS,
  type FailedHandoverVerifyBody,
  type FailedHandoverVerifyResult,
  type FailedHandoverVerifyVerdict,
  type PaginatedResponse,
  type PendingFailedHandoverItem,
} from "../types/admin";

export function FailedHandoversPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [offset, setOffset] = useState(0);
  const [queue, setQueue] = useState<PaginatedResponse<PendingFailedHandoverItem> | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);

  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [verdict, setVerdict] = useState<FailedHandoverVerifyVerdict | "">("");
  const [notes, setNotes] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [pending, setPending] = useState<FailedHandoverVerifyBody | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [result, setResult] = useState<FailedHandoverVerifyResult | null>(null);

  const seqRef = useRef(0);

  const loadPending = useCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    setLoadError(null);
    try {
      const data = await listPendingFailedHandovers(token, {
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
  }, [token, offset]);

  useEffect(() => {
    void loadPending();
  }, [loadPending]);

  const selected = queue?.items.find((item) => item.order_id === selectedOrderId) ?? null;

  const selectOrder = (orderId: string) => {
    setSelectedOrderId(orderId);
    setVerdict("");
    setNotes("");
    setValidationError(null);
    setPending(null);
    setSubmitError(null);
    setResult(null);
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    const checked = validateFailedHandoverVerify({ verdict, notes });
    if (!checked.ok) {
      setValidationError(checked.error);
      setPending(null);
      return;
    }
    setValidationError(null);
    setPending(checked.value);
  };

  const confirm = async () => {
    if (!pending || !selectedOrderId) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const res = await verifyFailedHandover(token, {
        orderId: selectedOrderId,
        body: pending,
      });
      setResult(res);
      setPending(null);
      setVerdict("");
      setNotes("");
      void loadPending();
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
        <h1 className="page-title">Failed Handovers</h1>
        <p className="page-description">
          Review deliveries that could not be handed over to the customer and confirm whether the
          customer was at fault or dismiss the report.
        </p>
      </div>

      <div className="toolbar">
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadPending()}
          disabled={loading}
        >
          Refresh queue
        </button>
      </div>

      <ErrorBanner error={loadError} />

      <div className="split-grid">
        <div className="card">
          <h2 className="section-title">Pending failed handovers</h2>
          {loading && !queue ? (
            <Loading />
          ) : !queue || queue.items.length === 0 ? (
            <Empty>No failed handovers pending review.</Empty>
          ) : (
            <>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Customer Trust</th>
                    <th>Fulfilment</th>
                    <th>COD Due (PKR)</th>
                    <th>Status</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {queue.items.map((item) => (
                    <tr
                      key={item.order_id}
                      className={selectedOrderId === item.order_id ? "row-selected" : undefined}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{item.order_number}</div>
                        <div className="field-hint">{item.failed_handover_reason ?? "—"}</div>
                      </td>
                      <td>
                        {item.customer_trust ? (
                          <div>
                            <StatusBadge status={item.customer_trust.tier} />
                            <div className="field-hint">
                              {item.customer_trust.completed_orders} completed ·{" "}
                              {item.customer_trust.verified_refusals_30d} strike(s)
                            </div>
                          </div>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td>{item.fulfilment_type}</td>
                      <td>{item.total_cod_due_pkr}</td>
                      <td>
                        <StatusBadge status={item.failed_handover_admin_status} />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => selectOrder(item.order_id)}
                        >
                          Review {item.order_number}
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
            <Empty>Select a failed handover order to inspect evidence and verify it.</Empty>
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
                <StatusBadge status={selected.failed_handover_admin_status} />
              </div>

              <dl className="kv-list" style={{ marginTop: 12 }}>
                <dt>Order ID</dt>
                <dd>{selected.order_id}</dd>
                <dt>Customer ID</dt>
                <dd>{selected.customer_id}</dd>
                {selected.customer_trust && (
                  <>
                    <dt>Customer Trust</dt>
                    <dd>
                      <StatusBadge status={selected.customer_trust.tier} />{" "}
                      <span className="field-hint">
                        {selected.customer_trust.completed_orders} completed ·{" "}
                        {selected.customer_trust.verified_refusals_30d} strike(s) (30d) · Cap PKR{" "}
                        {selected.customer_trust.max_cod_pkr}
                      </span>
                    </dd>
                  </>
                )}
                <dt>Fulfilment</dt>
                <dd>{selected.fulfilment_type}</dd>
                <dt>Total COD due</dt>
                <dd>PKR {selected.total_cod_due_pkr}</dd>
                <dt>Failed at</dt>
                <dd>{selected.failed_handover_at ?? "—"}</dd>
                <dt>Reason</dt>
                <dd>{selected.failed_handover_reason ?? "—"}</dd>
                <dt>Evidence note</dt>
                <dd>{selected.failed_handover_evidence_note ?? "—"}</dd>
              </dl>

              <h3 className="section-title" style={{ marginTop: 16 }}>
                Handover evidence image
              </h3>
              {selected.failed_handover_image_signed_url || selected.failed_handover_image_path ? (
                <SignedImagePreview
                  idKey={selected.order_id}
                  signedUrl={selected.failed_handover_image_signed_url}
                  alt={`Failed handover evidence for ${selected.order_number}`}
                  onRefresh={() => void loadPending()}
                />
              ) : (
                <p style={{ color: "var(--sw-text-muted)" }}>No evidence image attached.</p>
              )}

              {result && (
                <div className="alert alert-success" role="status" style={{ marginTop: 12 }}>
                  Verification saved: <strong>{result.failed_handover_admin_status}</strong> ·
                  Rolling 30d verified count: {result.rolling_30d_verified_count} · Review needed:{" "}
                  {result.failed_handover_review_needed ? "Yes" : "No"}
                  {result.auto_restricted ? " · Account auto-restricted" : ""} · Audit log:{" "}
                  <code>{result.audit_log_id}</code>
                </div>
              )}

              <form onSubmit={handleSubmit} style={{ marginTop: 16 }}>
                <h3 className="section-title">Verify failed handover</h3>
                <div className="radio-row" role="radiogroup" aria-label="Failed handover verdict">
                  {FAILED_HANDOVER_VERIFY_VERDICTS.map((v) => (
                    <label key={v} className="radio-chip">
                      <input
                        type="radio"
                        name="failed-handover-verdict"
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

                <div className="form-group" style={{ marginTop: 12 }}>
                  <label className="form-label" htmlFor="failed-handover-notes">
                    Notes (optional)
                  </label>
                  <textarea
                    id="failed-handover-notes"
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
                      Confirm <strong>{pending.verdict}</strong> for{" "}
                      <strong>{selected.order_number}</strong>?
                    </p>
                    <div className="toolbar" style={{ marginBottom: 0 }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={submitting}
                        onClick={confirm}
                      >
                        {submitting ? "Saving…" : "Confirm verification"}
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
                    Submit verification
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
