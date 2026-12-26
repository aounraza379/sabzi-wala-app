import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { DocumentViewer } from "../components/DocumentViewer";
import {
  Empty,
  ErrorBanner,
  Loading,
  Pager,
  StatusBadge,
  ValidationBanner,
} from "../components/ui";
import {
  decideVerification,
  getVerificationRequest,
  listVerificationQueue,
  MAX_PAGE_LIMIT,
} from "../lib/adminApi";
import { MAX_REASON_LENGTH, validateVerificationDecision } from "../lib/validation";
import {
  VERIFICATION_DECISIONS,
  VERIFICATION_QUEUE_STATUSES,
  type PaginatedResponse,
  type VerificationDecision,
  type VerificationDecisionBody,
  type VerificationDecisionResult,
  type VerificationQueueItem,
  type VerificationRequestDetail,
} from "../types/admin";

export function SellerVerificationPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [statusFilter, setStatusFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [queue, setQueue] = useState<PaginatedResponse<VerificationQueueItem> | null>(null);
  const [queueLoading, setQueueLoading] = useState(false);
  const [queueError, setQueueError] = useState<unknown>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<VerificationRequestDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<unknown>(null);

  const [decision, setDecision] = useState<VerificationDecision | "">("");
  const [reason, setReason] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [pending, setPending] = useState<VerificationDecisionBody | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [result, setResult] = useState<VerificationDecisionResult | null>(null);

  const queueSeq = useRef(0);
  const detailSeq = useRef(0);

  const loadQueue = useCallback(async () => {
    const seq = ++queueSeq.current;
    setQueueLoading(true);
    setQueueError(null);
    try {
      const data = await listVerificationQueue(token, {
        status: statusFilter || undefined,
        limit: MAX_PAGE_LIMIT,
        offset,
      });
      if (queueSeq.current !== seq) return;
      setQueue(data);
    } catch (err) {
      if (queueSeq.current !== seq) return;
      setQueueError(err);
    } finally {
      if (queueSeq.current === seq) setQueueLoading(false);
    }
  }, [token, statusFilter, offset]);

  const loadDetail = useCallback(
    async (requestId: string | null) => {
      const seq = ++detailSeq.current;
      if (!requestId) {
        setDetail(null);
        setDetailLoading(false);
        return;
      }
      setDetailLoading(true);
      setDetailError(null);
      try {
        const data = await getVerificationRequest(token, { requestId });
        if (detailSeq.current !== seq) return;
        setDetail(data);
      } catch (err) {
        if (detailSeq.current !== seq) return;
        setDetail(null);
        setDetailError(err);
      } finally {
        if (detailSeq.current === seq) setDetailLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    void loadDetail(selectedId);
  }, [loadDetail, selectedId]);

  const selectRequest = (requestId: string) => {
    setSelectedId(requestId);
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
    const checked = validateVerificationDecision({ decision, reason });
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
      const res = await decideVerification(token, { requestId: selectedId, body: pending });
      setResult(res);
      setPending(null);
      setDecision("");
      setReason("");
      void loadQueue();
      void loadDetail(selectedId);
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
        <h1 className="page-title">Seller Verification</h1>
        <p className="page-description">
          Review new vegetable shop applications, check their submitted documents, and approve or
          reject them.
        </p>
      </div>

      <div className="split-grid">
        <div className="card">
          <div className="form-group">
            <label className="form-label" htmlFor="vq-status">
              Queue status
            </label>
            <select
              id="vq-status"
              className="form-input"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All queue statuses</option>
              {VERIFICATION_QUEUE_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <ErrorBanner error={queueError} />
          {queueLoading && !queue && <Loading label="Loading queue…" />}
          {queue && queue.items.length === 0 && !queueLoading && <Empty>No sellers in the queue.</Empty>}
          {queue && queue.items.length > 0 && (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Shop</th>
                  <th>Seller status</th>
                  <th>Latest request</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {queue.items.map((item) => (
                  <tr
                    key={item.seller_id}
                    className={item.latest_request_id === selectedId ? "row-selected" : undefined}
                  >
                    <td>
                      {item.shop_name_en}
                      <div className="field-hint">{item.owner_full_name ?? "—"}</div>
                    </td>
                    <td>
                      <StatusBadge status={item.verification_status} />
                    </td>
                    <td>
                      <StatusBadge status={item.latest_request_status} />
                      <div className="field-hint">{item.latest_request_tier ?? ""}</div>
                    </td>
                    <td>
                      {item.latest_request_id ? (
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => selectRequest(item.latest_request_id as string)}
                        >
                          Review {item.shop_name_en}
                        </button>
                      ) : (
                        <span className="field-hint">No request</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {queue && (
            <Pager
              total={queue.total}
              limit={queue.limit}
              offset={queue.offset}
              hasMore={queue.has_more}
              onChange={setOffset}
            />
          )}
        </div>

        <div className="card">
          {!selectedId && <Empty>Select a request to review.</Empty>}
          {selectedId && detailLoading && !detail && <Loading label="Loading request…" />}
          <ErrorBanner error={detailError} />
          {detail && (
            <div>
              <h2 style={{ marginTop: 0 }}>{detail.shop_name_en}</h2>
              <dl>
                <dt>Urdu name</dt>
                <dd>{detail.shop_name_ur}</dd>
                <dt>Owner</dt>
                <dd>{detail.owner_full_name ?? "—"}</dd>
                <dt>Phone</dt>
                <dd>{detail.contact_phone ?? "—"}</dd>
                <dt>Address</dt>
                <dd>{detail.shop_address ?? "—"}</dd>
                <dt>Tier</dt>
                <dd>{detail.verification_tier}</dd>
                <dt>Request status</dt>
                <dd>
                  <StatusBadge status={detail.status} />
                </dd>
                <dt>Seller status</dt>
                <dd>
                  <StatusBadge status={detail.seller_verification_status} />
                </dd>
                {detail.request_reason && (
                  <>
                    <dt>Request reason</dt>
                    <dd>{detail.request_reason}</dd>
                  </>
                )}
                {detail.admin_notes && (
                  <>
                    <dt>Admin notes</dt>
                    <dd>{detail.admin_notes}</dd>
                  </>
                )}
              </dl>

              <h3>Documents</h3>
              <div className="inline-actions" style={{ marginBottom: 8 }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => void loadDetail(selectedId)}
                >
                  Refresh document links
                </button>
              </div>
              {detail.documents.length === 0 && <Empty>No documents uploaded.</Empty>}
              {detail.documents.map((doc) => (
                <DocumentViewer
                  key={doc.id}
                  document={doc}
                  onRefresh={() => void loadDetail(selectedId)}
                />
              ))}

              <h3>Decision</h3>
              {result && (
                <div className="alert alert-success" role="status">
                  <div>Decision recorded.</div>
                  <div>Request status: {result.request_status}</div>
                  <div>Seller verification status: {result.seller_verification_status}</div>
                  <div>Audit log ID: {result.audit_log_id}</div>
                </div>
              )}
              <ErrorBanner error={submitError} />
              <ValidationBanner message={validationError} />
              {detail.status !== "PENDING" ? (
                <div className="alert alert-info" role="status">
                  Already decided — awaiting updated documents from seller.
                </div>
              ) : (
                <>
                  <form onSubmit={handleSubmit} noValidate>
                    <fieldset className="form-group" style={{ border: 0, padding: 0 }}>
                      <legend className="form-label">Decision</legend>
                      {VERIFICATION_DECISIONS.map((d) => (
                        <label key={d} style={{ display: "block" }}>
                          <input
                            type="radio"
                            name="decision"
                            value={d}
                            checked={decision === d}
                            onChange={() => {
                              setDecision(d);
                              setPending(null);
                            }}
                          />{" "}
                          {d}
                        </label>
                      ))}
                    </fieldset>
                    <div className="form-group">
                      <label className="form-label" htmlFor="vd-reason">
                        Reason {decision === "APPROVE" ? "(optional)" : "(required)"}
                      </label>
                      <textarea
                        id="vd-reason"
                        className="form-input"
                        rows={3}
                        maxLength={MAX_REASON_LENGTH}
                        value={reason}
                        onChange={(e) => {
                          setReason(e.target.value);
                          setPending(null);
                        }}
                      />
                      <div className="field-hint">
                        {reason.length}/{MAX_REASON_LENGTH}
                      </div>
                    </div>
                    <button type="submit" className="btn btn-primary" disabled={submitting}>
                      Submit decision
                    </button>
                  </form>

                  {pending && (
                    <div className="alert alert-warning" role="alertdialog" style={{ marginTop: 12 }}>
                      <div>
                        Confirm <strong>{pending.decision}</strong> for {detail.shop_name_en}? This cannot
                        be undone.
                      </div>
                      <div className="inline-actions" style={{ marginTop: 8 }}>
                        <button
                          type="button"
                          className="btn btn-danger"
                          disabled={submitting}
                          onClick={() => void confirm()}
                        >
                          Confirm decision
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
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
