import { useAuth } from "../auth/AuthContext";

interface SectionPlaceholderProps {
  title: string;
  description: string;
  milestone: string;
}

function SectionPlaceholder({ title, description, milestone }: SectionPlaceholderProps) {
  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">{title}</h1>
        <p className="page-description">{description}</p>
      </div>

      <div className="card">
        <p style={{ margin: "0 0 8px", fontWeight: 600 }}>Module scaffold ready</p>
        <p style={{ margin: 0, color: "var(--sw-text-muted)", lineHeight: 1.5 }}>
          This view will be wired to the live backend admin endpoints in{" "}
          <strong>{milestone}</strong>.
        </p>
      </div>
    </section>
  );
}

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

export function SellerVerificationPage() {
  return (
    <SectionPlaceholder
      title="Seller Verification"
      description="Review seller verification submissions, inspect CNIC and shop documents, and approve or reject applications."
      milestone="Milestone M13"
    />
  );
}

export function GlobalLibraryPage() {
  return (
    <SectionPlaceholder
      title="Global Library"
      description="Create, update, and manage canonical global produce catalog items and imagery."
      milestone="Milestone M13"
    />
  );
}

export function EscalationsPage() {
  return (
    <SectionPlaceholder
      title="Prep-Cancel Escalations"
      description="Inspect and resolve seller-initiated preparing-stage cancellation escalations."
      milestone="Milestone M14"
    />
  );
}

export function ComplaintsPage() {
  return (
    <SectionPlaceholder
      title="Complaints"
      description="Review customer order complaints, inspect evidence, and record admin resolution outcomes."
      milestone="Milestone M14"
    />
  );
}

export function CodDiscrepanciesPage() {
  return (
    <SectionPlaceholder
      title="COD Discrepancies"
      description="Investigate cash-on-delivery amount discrepancies between customer and seller confirmations."
      milestone="Milestone M14"
    />
  );
}

export function FailedHandoversPage() {
  return (
    <SectionPlaceholder
      title="Failed Handovers"
      description="Review orders that failed delivery handover and apply strike or closure decisions."
      milestone="Milestone M14"
    />
  );
}

export function AdminUsersPage() {
  return (
    <SectionPlaceholder
      title="Admin Users"
      description="Grant or revoke Operational Admin roles and manage admin access across accounts."
      milestone="Milestone M15"
    />
  );
}

export function PlatformSettingsPage() {
  return (
    <SectionPlaceholder
      title="Platform Settings"
      description="Configure global SLA timers, strike thresholds, and marketplace operational defaults."
      milestone="Milestone M15"
    />
  );
}

export function TaxonomyPage() {
  return (
    <SectionPlaceholder
      title="Cities / Areas / Categories"
      description="Manage supported cities, delivery areas, and produce categories."
      milestone="Milestone M15"
    />
  );
}

export function AuditLogsPage() {
  return (
    <SectionPlaceholder
      title="Audit Logs"
      description="Inspect immutable administrative audit trails and security events."
      milestone="Milestone M15"
    />
  );
}
