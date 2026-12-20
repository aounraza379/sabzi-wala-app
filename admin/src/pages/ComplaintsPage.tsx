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
import { listAdminComplaints, MAX_PAGE_LIMIT, resolveComplaint } from "../lib/adminApi";
import { MAX_REASON_LENGTH, validateComplaintResolve } from "../lib/validation";
import {
  COMPLAINT_RESOLVE_VERDICTS,
  COMPLAINT_STATUSES,
  type AdminComplaintItem,
  type ComplaintResolveBody,
  type ComplaintResolveResult,
  type ComplaintResolveVerdict,
  type PaginatedResponse,
} from "../types/admin";

export function ComplaintsPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [statusFilter, setStatusFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [queue, setQueue] = useState<PaginatedResponse<AdminComplaintItem> | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [verdict, setVerdict] = useState<ComplaintResolveVerdict | "">("");
  const [notes, setNotes] = useState("");
  const [issueFormalWarning, setIssueFormalWarning] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [pending, setPending] = useState<ComplaintResolveBody | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [result, setResult] = useState<ComplaintResolveResult | null>(null);

  const seqRef = useRef(0);

  const loadComplaints = useCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    setLoadError(null);
    try {
      const data = await listAdminComplaints(token, {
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
    void loadComplaints();
  }, [loadComplaints]);

  const selected = queue?.items.find((item) => item.id === selectedId) ?? null;

  const selectComplaint = (complaintId: string) => {
    setSelectedId(complaintId);
    setVerdict("");
    setNotes("");
    setIssueFormalWarning(false);
    setValidationError(null);
    setPending(null);
    setSubmitError(null);
    setResult(null);
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    const checked = validateComplaintResolve({ verdict, notes, issueFormalWarning });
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
      const res = await resolveComplaint(token, {
        complaintId: selectedId,
        body: pending,
      });
      setResult(res);
      setPending(null);
      setVerdict("");
      setNotes("");
      setIssueFormalWarning(false);
      void loadComplaints();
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
        <h1 className="page-title">Complaints</h1>
        <p className="page-description">
          Review customer reports about order quality or delivery issues, check any photos, and
          record the final decision.
        </p>
      </div>

      <div className="toolbar">
        <label className="form-label" htmlFor="complaint-status-filter">
          Status
        </label>
        <select
          id="complaint-status-filter"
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
          {COMPLAINT_STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => void loadComplaints()}
          disabled={loading}
        >
          Refresh
        </button>
      </div>

      <ErrorBanner error={loadError} />

      <div className="split-grid">
        <div className="card">
          <h2 className="section-title">Complaints queue</h2>
          {loading && !queue ? (
            <Loading />
          ) : !queue || queue.items.length === 0 ? (
            <Empty>No complaints match this filter.</Empty>
          ) : (
            <>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Evidence</th>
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
                        <div className="field-hint">PKR {item.total_cod_due_pkr}</div>
                      </td>
                      <td>{item.complaint_type}</td>
                      <td>
                        <StatusBadge status={item.status} />
                      </td>
                      <td>{item.evidence_files.length}</td>
                      <td>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => selectComplaint(item.id)}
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
            <Empty>Select a complaint from the list to inspect evidence and resolve it.</Empty>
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
                  {selected.order_number} — {selected.complaint_type}
                </h2>
                <StatusBadge status={selected.status} />
              </div>

              <dl className="kv-list" style={{ marginTop: 12 }}>
                <dt>Complaint ID</dt>
                <dd>{selected.id}</dd>
                <dt>Order status</dt>
                <dd>{selected.order_status}</dd>
                <dt>Total COD due</dt>
                <dd>PKR {selected.total_cod_due_pkr}</dd>
                <dt>Description</dt>
                <dd>{selected.description}</dd>
                <dt>Seller response</dt>
                <dd>{selected.seller_response ?? "—"}</dd>
                {selected.admin_verdict_notes && (
                  <>
                    <dt>Admin verdict notes</dt>
                    <dd>{selected.admin_verdict_notes}</dd>
                  </>
                )}
              </dl>

              <h3 className="section-title" style={{ marginTop: 16 }}>
                Evidence files
              </h3>
              <EvidenceViewer
                evidenceFiles={selected.evidence_files}
                onRefresh={() => void loadComplaints()}
              />

              {result && (
                <div className="alert alert-success" role="status" style={{ marginTop: 12 }}>
                  Complaint resolved: <strong>{result.status}</strong> · Order complaint open:{" "}
                  {result.order_complaint_open ? "Yes" : "No"} · Audit log:{" "}
                  <code>{result.audit_log_id}</code>
                </div>
              )}

              <form onSubmit={handleSubmit} style={{ marginTop: 16 }}>
                <h3 className="section-title">Resolve complaint</h3>
                <div className="radio-row" role="radiogroup" aria-label="Complaint verdict">
                  {COMPLAINT_RESOLVE_VERDICTS.map((v) => (
                    <label key={v} className="radio-chip">
                      <input
                        type="radio"
                        name="complaint-verdict"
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
                  <label className="form-label" htmlFor="complaint-notes">
                    Resolution notes (required)
                  </label>
                  <textarea
                    id="complaint-notes"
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

                <div className="form-group">
                  <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                    <input
                      type="checkbox"
                      checked={issueFormalWarning}
                      onChange={(e) => {
                        setIssueFormalWarning(e.target.checked);
                        setPending(null);
                      }}
                    />
                    Issue formal warning to seller
                  </label>
                </div>

                <ValidationBanner message={validationError} />
                <ErrorBanner error={submitError} />

                {pending ? (
                  <div className="confirm-box">
                    <p style={{ margin: "0 0 8px" }}>
                      Confirm <strong>{pending.verdict}</strong> for complaint on{" "}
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
