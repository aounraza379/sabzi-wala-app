import { useAuth } from "../auth/AuthContext";

export function DashboardOverviewPage() {
  const { me, isSuperAdmin } = useAuth();

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Admin Dashboard</h1>
        <p className="page-description">
          Welcome back, {me?.full_name?.trim() || me?.email || "Admin"}. Review queues and
          operational tools are organized in the sidebar.
        </p>
      </div>

      <div className="card">
        <p style={{ margin: 0, color: "var(--sw-text-muted)", lineHeight: 1.5 }}>
          Your session is verified against PostgreSQL via <code>GET /api/v1/auth/me</code>.{" "}
          {isSuperAdmin
            ? "You have full Operational Admin and Super Admin access."
            : "You have Operational Admin access. Super Admin configuration sections are restricted."}
        </p>
      </div>

      <div className="card-grid">
        <div className="card">
          <div className="stat-label">Verification &amp; Catalog</div>
          <div className="stat-value">Milestone M13</div>
        </div>
        <div className="card">
          <div className="stat-label">Disputes &amp; COD</div>
          <div className="stat-value">Milestone M14</div>
        </div>
        {isSuperAdmin && (
          <div className="card">
            <div className="stat-label">Governance &amp; Settings</div>
            <div className="stat-value">Milestone M15</div>
          </div>
        )}
      </div>
    </section>
  );
}
