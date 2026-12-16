import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { Empty, ErrorBanner, Loading, Pager, StatusBadge, ValidationBanner } from "../components/ui";
import {
  createAdminUser,
  listAdminUsers,
  MAX_PAGE_LIMIT,
  revokeAdminUser,
} from "../lib/adminApi";
import { validateAdminUserCreate } from "../lib/validation";
import type {
  AdminUserCreateResult,
  AdminUserItem,
  AdminUserRevokeResult,
  PaginatedResponse,
} from "../types/admin";

const PAGE_LIMIT = MAX_PAGE_LIMIT;

export function AdminUsersPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [includeRevoked, setIncludeRevoked] = useState(false);
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<PaginatedResponse<AdminUserItem> | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);

  // Create form
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [createValidationError, setCreateValidationError] = useState<string | null>(null);
  const [createError, setCreateError] = useState<unknown>(null);
  const [createResult, setCreateResult] = useState<AdminUserCreateResult | null>(null);
  const [creating, setCreating] = useState(false);

  // Revoke state
  const [confirmRevokeId, setConfirmRevokeId] = useState<string | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [revokeError, setRevokeError] = useState<unknown>(null);
  const [revokeResult, setRevokeResult] = useState<AdminUserRevokeResult | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const res = await listAdminUsers(token, {
        includeRevoked,
        limit: PAGE_LIMIT,
        offset,
      });
      setData(res);
    } catch (err) {
      setLoadError(err);
    } finally {
      setLoading(false);
    }
  }, [token, includeRevoked, offset]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    setCreateError(null);
    setCreateResult(null);
    const checked = validateAdminUserCreate({ email, password, fullName });
    if (!checked.ok) {
      setCreateValidationError(checked.error);
      return;
    }
    setCreateValidationError(null);
    setCreating(true);
    try {
      const res = await createAdminUser(token, { body: checked.value });
      setCreateResult(res);
      setEmail("");
      setPassword("");
      setFullName("");
      await load();
    } catch (err) {
      setCreateError(err);
    } finally {
      setCreating(false);
    }
  };

  const handleRevoke = async (userId: string) => {
    setRevokeError(null);
    setRevokeResult(null);
    setRevokingId(userId);
    try {
      const res = await revokeAdminUser(token, { userId });
      setRevokeResult(res);
      setConfirmRevokeId(null);
      await load();
    } catch (err) {
      setRevokeError(err);
    } finally {
      setRevokingId(null);
    }
  };

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Admin Users</h1>
        <p className="page-description">
          Provision new Operational Admin accounts and revoke active Operational Admin access.
          Super Admin accounts cannot be revoked here.
        </p>
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ marginTop: 0 }}>Create Operational Admin</h2>
        <ErrorBanner error={createError} />
        <ValidationBanner message={createValidationError} />
        {createResult && (
          <div className="alert alert-success" role="status">
            <div>Operational Admin created: {createResult.email}</div>
            <div>User ID: {createResult.user_id}</div>
            <div>Audit log ID: {createResult.audit_log_id}</div>
          </div>
        )}
        <form onSubmit={(e) => void handleCreate(e)} noValidate>
          <div className="split-grid">
            <div className="form-group">
              <label className="form-label" htmlFor="admin-create-email">
                Email
              </label>
              <input
                id="admin-create-email"
                type="email"
                className="form-input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="ops@sabziwala.pk"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="admin-create-fullname">
                Full name
              </label>
              <input
                id="admin-create-fullname"
                className="form-input"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Ayesha Khan"
              />
            </div>
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="admin-create-password">
              Temporary password (8–128 chars)
            </label>
            <input
              id="admin-create-password"
              type="password"
              className="form-input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={creating}>
            Create operational admin
          </button>
        </form>
      </div>

      <div className="card">
        <div className="toolbar" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <h2 style={{ margin: 0 }}>Admin Accounts</h2>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <input
              type="checkbox"
              checked={includeRevoked}
              onChange={(e) => {
                setOffset(0);
                setIncludeRevoked(e.target.checked);
              }}
            />
            Include revoked
          </label>
        </div>

        <ErrorBanner error={loadError} />
        <ErrorBanner error={revokeError} />
        {revokeResult && (
          <div className="alert alert-success" role="status">
            <div>Revoked {revokeResult.role} for user {revokeResult.user_id}.</div>
            <div>Audit log ID: {revokeResult.audit_log_id}</div>
          </div>
        )}

        {loading && <Loading label="Loading admin users…" />}
        {!loading && data && data.items.length === 0 && (
          <Empty>No admin accounts found.</Empty>
        )}
        {!loading && data && data.items.length > 0 && (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Email</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => {
                    const isRevoked = !item.is_active || item.revoked_at !== null;
                    const canRevoke = item.role === "operational_admin" && !isRevoked;
                    const isConfirming = confirmRevokeId === item.user_id;
                    return (
                      <tr key={`${item.user_id}-${item.role}`}>
                        <td>{item.full_name || "—"}</td>
                        <td>{item.email || "—"}</td>
                        <td>
                          <code>{item.role}</code>
                        </td>
                        <td>
                          <StatusBadge status={isRevoked ? "REVOKED" : "ACTIVE"} />
                        </td>
                        <td>{item.created_at}</td>
                        <td>
                          {canRevoke ? (
                            isConfirming ? (
                              <span style={{ display: "inline-flex", gap: 6 }}>
                                <button
                                  type="button"
                                  className="btn btn-danger"
                                  disabled={revokingId === item.user_id}
                                  onClick={() => void handleRevoke(item.user_id)}
                                >
                                  Confirm revoke
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-secondary"
                                  disabled={revokingId === item.user_id}
                                  onClick={() => setConfirmRevokeId(null)}
                                >
                                  Cancel
                                </button>
                              </span>
                            ) : (
                              <button
                                type="button"
                                className="btn btn-danger"
                                onClick={() => setConfirmRevokeId(item.user_id)}
                              >
                                Revoke
                              </button>
                            )
                          ) : (
                            <span style={{ color: "var(--sw-text-muted)" }}>—</span>
                          )}
                        </td>
                      </tr>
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
