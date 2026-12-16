import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";
import { AccessDeniedPage } from "../pages/AccessDeniedPage";

function AuthLoadingScreen() {
  return (
    <div className="auth-screen" role="status" aria-live="polite">
      <div className="auth-card" style={{ textAlign: "center" }}>
        <div className="spinner" />
        <p style={{ margin: 0, fontWeight: 600 }}>Verifying admin session…</p>
      </div>
    </div>
  );
}

export function RequireAdmin() {
  const { session, loading, isAdmin, denialReason } = useAuth();
  const location = useLocation();

  if (loading) {
    return <AuthLoadingScreen />;
  }

  if (!session) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (!isAdmin || denialReason) {
    return <AccessDeniedPage />;
  }

  return <Outlet />;
}

export function RequireSuperAdmin() {
  const { loading, isSuperAdmin } = useAuth();

  if (loading) {
    return <AuthLoadingScreen />;
  }

  if (!isSuperAdmin) {
    return (
      <section className="card" aria-labelledby="super-admin-required-heading">
        <h1 id="super-admin-required-heading" className="page-title">
          Super Admin Access Required
        </h1>
        <p className="page-description" style={{ marginBottom: 18 }}>
          This section is restricted to Super Admins. Your current account has Operational Admin
          access only.
        </p>
        <Link to="/" className="btn btn-primary">
          Back to Dashboard
        </Link>
      </section>
    );
  }

  return <Outlet />;
}
