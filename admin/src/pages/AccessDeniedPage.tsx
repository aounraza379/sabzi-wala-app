import { useState } from "react";
import { useAuth } from "../auth/AuthContext";

export function AccessDeniedPage() {
  const { denialReason, me, session, signOut } = useAuth();
  const [signingOut, setSigningOut] = useState(false);

  const handleSignOut = async () => {
    setSigningOut(true);
    try {
      await signOut();
    } finally {
      setSigningOut(false);
    }
  };

  const accountEmail = me?.email ?? session?.user?.email ?? null;

  return (
    <main className="auth-screen">
      <div className="auth-card" role="alert">
        <div className="brand-mark">
          <span className="brand-badge">SW</span>
          <div>
            <div className="brand-title">Sabzi Wala</div>
            <div className="brand-subtitle">Admin Console</div>
          </div>
        </div>

        <h1 className="auth-heading">Access Denied</h1>
        <p className="auth-subtext">
          {denialReason ??
            "You do not have permission to access the Sabzi Wala Admin Console."}
        </p>

        {accountEmail && (
          <div className="alert alert-warning">
            Signed in as <strong>{accountEmail}</strong>
          </div>
        )}

        <button
          type="button"
          className="btn btn-danger btn-full"
          onClick={handleSignOut}
          disabled={signingOut}
        >
          {signingOut ? "Signing out…" : "Sign out"}
        </button>
      </div>
    </main>
  );
}
