import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

interface NavItem {
  to: string;
  label: string;
  end?: boolean;
}

const SHARED_NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/verifications", label: "Seller Verification" },
  { to: "/global-library", label: "Global Library" },
  { to: "/moderation", label: "Listing & Review Moderation" },
  { to: "/escalations", label: "Prep-Cancel Escalations" },
  { to: "/complaints", label: "Complaints" },
  { to: "/cod-discrepancies", label: "COD Discrepancies" },
  { to: "/failed-handovers", label: "Failed Handovers" },
];

const SUPER_ADMIN_NAV_ITEMS: NavItem[] = [
  { to: "/admin-users", label: "Admin Users" },
  { to: "/platform-settings", label: "Platform Settings" },
  { to: "/taxonomy", label: "Cities / Areas / Categories" },
  { to: "/audit-logs", label: "Audit Logs" },
];

export function AdminLayout() {
  const { me, isSuperAdmin, signOut } = useAuth();
  const [signingOut, setSigningOut] = useState(false);
  const [logoFailed, setLogoFailed] = useState(false);

  const handleSignOut = async () => {
    setSigningOut(true);
    try {
      await signOut();
    } finally {
      setSigningOut(false);
    }
  };

  const roleLabel = isSuperAdmin ? "Super Admin" : "Operational Admin";
  const displayName = me?.full_name?.trim() || "Admin User";
  const displayEmail = me?.email ?? "";

  return (
    <div className="admin-shell">
      <aside className="admin-sidebar" aria-label="Admin navigation">
        <div className="sidebar-brand">
          {logoFailed ? (
            <span className="brand-badge" aria-hidden="true">
              SW
            </span>
          ) : (
            <img
              src="/logo.jpg"
              alt="Sabzi Wala"
              className="brand-logo"
              onError={() => setLogoFailed(true)}
            />
          )}
          <div>
            <div className="brand-title">Sabzi Wala — Admin Console</div>
          </div>
        </div>

        <nav className="sidebar-nav">
          <div>
            <div className="nav-section-label">Operations</div>
            <ul className="nav-list">
              {SHARED_NAV_ITEMS.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      isActive ? "nav-link nav-link-active" : "nav-link"
                    }
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>

          {isSuperAdmin && (
            <div>
              <div className="nav-section-label">Super Admin</div>
              <ul className="nav-list">
                {SUPER_ADMIN_NAV_ITEMS.map((item) => (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      className={({ isActive }) =>
                        isActive ? "nav-link nav-link-active" : "nav-link"
                      }
                    >
                      {item.label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </nav>

        <div className="sidebar-footer">
          <div>
            <span
              className={
                isSuperAdmin
                  ? "role-badge role-badge-super"
                  : "role-badge role-badge-operational"
              }
            >
              {roleLabel}
            </span>
          </div>

          <div className="user-summary">
            <div className="user-name">{displayName}</div>
            {displayEmail && <div className="user-email">{displayEmail}</div>}
          </div>

          <button
            type="button"
            className="btn btn-secondary btn-full"
            onClick={handleSignOut}
            disabled={signingOut}
          >
            {signingOut ? "Signing out…" : "Sign out"}
          </button>
        </div>
      </aside>

      <div className="admin-main">
        <header className="admin-topbar">
          <div className="topbar-meta">Sabzi Wala Operations &amp; Governance</div>
          <span
            className={
              isSuperAdmin
                ? "role-badge role-badge-super"
                : "role-badge role-badge-operational"
            }
          >
            {roleLabel}
          </span>
        </header>

        <main className="admin-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
