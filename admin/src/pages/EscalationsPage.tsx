import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import {
  Empty,
  ErrorBanner,
  Loading,
  Pager,
  StatusBadge,
  ValidationBanner,
} from "../components/ui";
import { listOrderEscalations, MAX_PAGE_LIMIT, resolvePrepCancel } from "../lib/adminApi";
import { MAX_REASON_LENGTH, validatePrepCancelResolve } from "../lib/validation";
import {
  PREP_CANCEL_RESOLVE_DECISIONS,
  type OrderEscalationItem,
  type PaginatedResponse,
  type PrepCancelResolveBody,
  type PrepCancelResolveDecision,
  type PrepCancelResolveResult,
} from "../types/admin";

function formatSlaCountdown(slaDeadlineAt: string | null): string {
  if (!slaDeadlineAt) return "—";
  const ms = Date.parse(slaDeadlineAt) - Date.now();
  if (!Number.isFinite(ms)) return slaDeadlineAt;
  if (ms <= 0) return "Overdue";
  const totalSeconds = Math.floor(ms / 1000);
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${mins}m ${String(secs).padStart(2, "0")}s remaining`;
}

export function EscalationsPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [offset, setOffset] = useState(0);
  const [queue, setQueue] = useState<PaginatedResponse<OrderEscalationItem> | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);

  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [decision, setDecision] = useState<PrepCancelResolveDecision | "">("");
  const [reason, setReason] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [pending, setPending] = useState<PrepCancelResolveBody | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [result, setResult] = useState<PrepCancelResolveResult | null>(null);

  const seqRef = useRef(0);

  const loadEscalations = useCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    setLoadError(null);
    try {
      const data = await listOrderEscalations(token, {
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
    void loadEscalations();
  }, [loadEscalations]);

  const selected = queue?.items.find((item) => item.order_id === selectedOrderId) ?? null;

  const selectOrder = (orderId: string) => {
    setSelectedOrderId(orderId);
    setDecision("");
    setReason("");
    setValidationError(null);
    setPending(null);
    setSubmitError(null);
    setResult(null);
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    const checked = validatePrepCancelResolve({ decision, reason });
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
      const res = await resolvePrepCancel(token, {
        orderId: selectedOrderId,
        body: pending,
      });
      setResult(res);
      setPending(null);
      setDecision("");
      setReason("");
      void loadEscalations();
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
        <h1 className="page-title">Prep-Cancel Escalations</h1>
        <p className="page-description">
          Handle cancellation requests where a customer wanted to cancel while the shop was already
          preparing the order and the seller disagreed.
        </p>
      </div>

      <div className="toolbar">
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadEscalations()}
          disabled={loading}
        >
          Refresh queue
        </button>
      </div>

      <ErrorBanner error={loadError} />

      <div className="split-grid">
        <div className="card">
          <h2 className="section-title">Escalated orders</h2>
          {loading && !queue ? (
            <Loading />
          ) : !queue || queue.items.length === 0 ? (
            <Empty>No escalated orders waiting for admin resolution.</Empty>
          ) : (
            <>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Origin</th>
                    <th>COD Due (PKR)</th>
                    <th>SLA</th>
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
                        <div className="field-hint">{item.fulfilment_type}</div>
                      </td>
                      <td>
                        <StatusBadge status={item.prep_cancel_origin_state ?? item.order_status} />
                      </td>
                      <td>{item.total_cod_due_pkr}</td>
                      <td>{formatSlaCountdown(item.sla_deadline_at)}</td>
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
            <Empty>Select an escalated order from the queue to review and resolve it.</Empty>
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
                <StatusBadge status={selected.order_status} />
              </div>

              <dl className="kv-list" style={{ marginTop: 12 }}>
                <dt>Order ID</dt>
                <dd>{selected.order_id}</dd>
                <dt>Origin state</dt>
                <dd>{selected.prep_cancel_origin_state ?? "—"}</dd>
                <dt>Fulfilment</dt>
                <dd>{selected.fulfilment_type}</dd>
                <dt>Total COD due</dt>
                <dd>PKR {selected.total_cod_due_pkr}</dd>
                <dt>Requested at</dt>
                <dd>{selected.prep_cancel_requested_at ?? "—"}</dd>
                <dt>SLA deadline</dt>
                <dd>
                  {selected.sla_deadline_at ?? "—"} ({formatSlaCountdown(selected.sla_deadline_at)})
                </dd>
              </dl>

              {result && (
                <div className="alert alert-success" role="status" style={{ marginTop: 12 }}>
                  Resolution saved: <strong>{result.order_status}</strong> · Stock restored:{" "}
                  {result.stock_restored ? "Yes" : "No"} · Paused seconds added:{" "}
                  {result.paused_seconds_added} · Audit log: <code>{result.audit_log_id}</code>
                </div>
              )}

              <form onSubmit={handleSubmit} style={{ marginTop: 16 }}>
                <h3 className="section-title">Resolve escalation</h3>
                <div className="radio-row" role="radiogroup" aria-label="Escalation decision">
                  {PREP_CANCEL_RESOLVE_DECISIONS.map((d) => (
                    <label key={d} className="radio-chip">
                      <input
                        type="radio"
                        name="escalation-decision"
                        value={d}
                        checked={decision === d}
                        onChange={() => {
                          setDecision(d);
                          setPending(null);
                        }}
                      />
                      {d}
                    </label>
                  ))}
                </div>

                <div className="form-group" style={{ marginTop: 12 }}>
                  <label className="form-label" htmlFor="escalation-reason">
                    Reason (required)
                  </label>
                  <textarea
                    id="escalation-reason"
                    className="form-input"
                    rows={3}
                    maxLength={MAX_REASON_LENGTH}
                    value={reason}
                    onChange={(e) => {
                      setReason(e.target.value);
                      setPending(null);
                    }}
                  />
                </div>

                <ValidationBanner message={validationError} />
                <ErrorBanner error={submitError} />

                {pending ? (
                  <div className="confirm-box">
                    <p style={{ margin: "0 0 8px" }}>
                      Confirm <strong>{pending.decision}</strong> for order{" "}
                      <strong>{selected.order_number}</strong>?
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
