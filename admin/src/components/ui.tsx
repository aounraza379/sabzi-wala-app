import { ApiRequestError } from "../lib/api";

export function friendlyError(err: unknown): {
  code: string;
  message: string;
  requestId: string | null;
  hint: string | null;
} {
  if (err instanceof ApiRequestError) {
    let hint: string | null = null;
    if (err.code === "FORBIDDEN_ROLE" || err.status === 403) {
      hint = "You do not have permission to do this.";
    } else if (err.status === 404) {
      hint = "That record was not found.";
    } else if (err.status === 409) {
      hint = "This record was changed by someone else. Reload and try again.";
    }
    return { code: err.code, message: err.message, requestId: err.requestId, hint };
  }
  return {
    code: "UNKNOWN_ERROR",
    message: err instanceof Error ? err.message : "Something went wrong.",
    requestId: null,
    hint: null,
  };
}

export function ErrorBanner({ error }: { error: unknown }) {
  if (!error) return null;
  const info = friendlyError(error);
  return (
    <div className="alert alert-error" role="alert">
      {info.hint && <div>{info.hint}</div>}
      <div>
        <strong>{info.code}</strong>: {info.message}
      </div>
      {info.requestId && <div className="field-hint">Request ID: {info.requestId}</div>}
    </div>
  );
}

export function ValidationBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="alert alert-warning" role="alert">
      {message}
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <p role="status" style={{ color: "var(--sw-text-muted)" }}>
      {label}
    </p>
  );
}

export function Empty({ children }: { children: string }) {
  return <p style={{ color: "var(--sw-text-muted)" }}>{children}</p>;
}

export function StatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="status-badge">—</span>;
  let tone = "";
  if (/APPROVED|VERIFIED|ACTIVE|PUBLISHED/.test(status)) tone = " status-badge-ok";
  else if (/REJECT|HIDDEN|DELIST|BAN/.test(status)) tone = " status-badge-bad";
  else if (/PENDING|HOLD|ADDITIONAL/.test(status)) tone = " status-badge-warn";
  return <span className={`status-badge${tone}`}>{status}</span>;
}

export function Pager({
  total,
  limit,
  offset,
  hasMore,
  onChange,
}: {
  total: number;
  limit: number;
  offset: number;
  hasMore: boolean;
  onChange: (nextOffset: number) => void;
}) {
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <div className="pager">
      <button
        type="button"
        className="btn btn-secondary"
        disabled={offset <= 0}
        onClick={() => onChange(Math.max(0, offset - limit))}
      >
        Previous
      </button>
      <span>
        {from}–{to} of {total}
      </span>
      <button
        type="button"
        className="btn btn-secondary"
        disabled={!hasMore}
        onClick={() => onChange(offset + limit)}
      >
        Next
      </button>
    </div>
  );
}
