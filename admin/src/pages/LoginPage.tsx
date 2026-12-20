import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { isSupabaseConfigured } from "../lib/supabase";

export function LoginPage() {
  const { session, loading, isAdmin, denialReason, signIn } = useAuth();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [logoFailed, setLogoFailed] = useState(false);

  const fromPath =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname ?? "/";

  if (!loading && session && isAdmin && !denialReason) {
    return <Navigate to={fromPath} replace />;
  }

  if (!loading && session && (!isAdmin || denialReason)) {
    return <Navigate to="/" replace />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);
    setSubmitting(true);
    try {
      await signIn(email, password);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Sign-in failed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-screen">
      <div className="auth-card">
        <div className="brand-mark">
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
            <div className="brand-title">Sabzi Wala</div>
            <div className="brand-subtitle">Admin Console</div>
          </div>
        </div>

        <h1 className="auth-heading">Sign in to Admin Console</h1>
        <p className="auth-subtext">
          Use your Sabzi Wala Operational Admin or Super Admin credentials.
        </p>

        {!isSupabaseConfigured && (
          <div className="alert alert-warning" role="status">
            Supabase environment variables are not configured. Copy{" "}
            <code>admin/.env.example</code> to <code>admin/.env</code> before signing in.
          </div>
        )}

        {errorMessage && (
          <div className="alert alert-error" role="alert">
            {errorMessage}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <div className="form-group">
            <label htmlFor="admin-email" className="form-label">
              Email address
            </label>
            <input
              id="admin-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              className="form-input"
              placeholder="admin@sabziwala.pk"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={submitting}
            />
          </div>

          <div className="form-group">
            <label htmlFor="admin-password" className="form-label">
              Password
            </label>
            <input
              id="admin-password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              className="form-input"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary btn-full"
            disabled={submitting || !email.trim() || !password}
          >
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </main>
  );
}
