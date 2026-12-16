import { Fragment, useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { Empty, ErrorBanner, Loading, Pager, ValidationBanner } from "../components/ui";
import { listAuditLogs, MAX_PAGE_LIMIT } from "../lib/adminApi";
import { validateAuditLogFilters } from "../lib/validation";
import type { AdminAuditLogItem, PaginatedResponse } from "../types/admin";

interface AppliedFilters {
  actionType?: string;
  targetEntityType?: string;
  adminUserId?: string;
}

export function AuditLogsPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [actionTypeInput, setActionTypeInput] = useState("");
  const [targetEntityInput, setTargetEntityInput] = useState("");
  const [adminUserIdInput, setAdminUserIdInput] = useState("");
  const [applied, setApplied] = useState<AppliedFilters>({});
  const [validationError, setValidationError] = useState<string | null>(null);

  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<PaginatedResponse<AdminAuditLogItem> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listAuditLogs(token, {
        actionType: applied.actionType,
        targetEntityType: applied.targetEntityType,
        adminUserId: applied.adminUserId,
        limit: MAX_PAGE_LIMIT,
        offset,
      });
      setData(res);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [token, applied, offset]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleApplyFilters = (event: React.FormEvent) => {
    event.preventDefault();
    const checked = validateAuditLogFilters({
      actionType: actionTypeInput,
      targetEntityType: targetEntityInput,
      adminUserId: adminUserIdInput,
    });
    if (!checked.ok) {
      setValidationError(checked.error);
      return;
    }
    setValidationError(null);
    setOffset(0);
    setApplied(checked.value);
  };

  const handleResetFilters = () => {
    setActionTypeInput("");
    setTargetEntityInput("");
    setAdminUserIdInput("");
    setValidationError(null);
    setOffset(0);
    setApplied({});
  };

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Audit Logs</h1>
        <p className="page-description">
          Inspect immutable administrative audit records with before/after JSON snapshots.
        </p>
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <ValidationBanner message={validationError} />
        <form onSubmit={handleApplyFilters} noValidate>
          <div className="split-grid">
            <div className="form-group">
              <label className="form-label" htmlFor="audit-action-type">
                Action type
              </label>
              <input
                id="audit-action-type"
                className="form-input"
                value={actionTypeInput}
                onChange={(e) => setActionTypeInput(e.target.value)}
                placeholder="e.g. PLATFORM_SETTINGS_UPDATED"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="audit-entity-type">
                Target entity type
              </label>
              <input
                id="audit-entity-type"
                className="form-input"
                value={targetEntityInput}
                onChange={(e) => setTargetEntityInput(e.target.value)}
                placeholder="e.g. platform_settings"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="audit-admin-user-id">
                Admin User ID (UUID)
              </label>
              <input
                id="audit-admin-user-id"
                className="form-input"
                value={adminUserIdInput}
                onChange={(e) => setAdminUserIdInput(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
              />
            </div>
          </div>
          <div className="toolbar">
            <button type="submit" className="btn btn-primary">
              Apply filters
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleResetFilters}>
              Reset
            </button>
          </div>
        </form>
      </div>

      <div className="card">
        <ErrorBanner error={error} />
        {loading && <Loading label="Loading audit logs…" />}
        {!loading && data && data.items.length === 0 && (
          <Empty>No audit logs match the current filters.</Empty>
        )}
        {!loading && data && data.items.length > 0 && (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Action</th>
                    <th>Entity</th>
                    <th>Admin</th>
                    <th>Reason</th>
                    <th>Snapshot</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => {
                    const isExpanded = expandedId === item.id;
                    return (
                      <Fragment key={item.id}>
                        <tr>
                          <td>{item.created_at}</td>
                          <td>
                            <code>{item.action_type}</code>
                          </td>
                          <td>
                            <code>{item.target_entity_type}</code>
                            {item.target_entity_id && (
                              <div className="field-hint">{item.target_entity_id}</div>
                            )}
                          </td>
                          <td>
                            <div>{item.admin_role}</div>
                            <div className="field-hint">{item.admin_user_id}</div>
                          </td>
                          <td>{item.reason || "—"}</td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-secondary"
                              onClick={() => setExpandedId(isExpanded ? null : item.id)}
                            >
                              {isExpanded ? "Hide JSON" : "Inspect JSON"}
                            </button>
                          </td>
                        </tr>
                        {isExpanded && (
                          <tr>
                            <td colSpan={6}>
                              <div className="split-grid">
                                <div>
                                  <strong>Before JSON</strong>
                                  <pre style={{ margin: "6px 0 0", overflowX: "auto" }}>
                                    {item.before_json
                                      ? JSON.stringify(item.before_json, null, 2)
                                      : "null"}
                                  </pre>
                                </div>
                                <div>
                                  <strong>After JSON</strong>
                                  <pre style={{ margin: "6px 0 0", overflowX: "auto" }}>
                                    {item.after_json
                                      ? JSON.stringify(item.after_json, null, 2)
                                      : "null"}
                                  </pre>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pager
              total={data.total}
              limit={data.limit}
              offset={data.offset}
              hasMore={data.has_more}
              onChange={(nextOffset) => setOffset(nextOffset)}
            />
          </>
        )}
      </div>
    </section>
  );
}
