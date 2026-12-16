import { useEffect, useState } from "react";
import type { AdminEvidenceLinkItem, VerificationDocument } from "../types/admin";

function useSignedLinkCountdown(
  resetKey: string,
  signedUrl: string | null,
  expiresInSeconds: number,
): number {
  const initial = signedUrl ? Math.max(1, expiresInSeconds) : 0;
  const [remaining, setRemaining] = useState<number>(initial);

  useEffect(() => {
    if (!signedUrl) {
      setRemaining(0);
      return;
    }
    const total = Math.max(1, expiresInSeconds);
    setRemaining(total);
    const interval = setInterval(() => {
      setRemaining((prev) => {
        if (prev <= 1) {
          clearInterval(interval);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(interval);
  }, [resetKey, signedUrl, expiresInSeconds]);

  return remaining;
}

function formatCountdown(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function DocumentViewer({
  document: doc,
  onRefresh,
}: {
  document: VerificationDocument;
  onRefresh: () => void;
}) {
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    setExpired(false);
    if (!doc.signed_url) return;
    const timer = setTimeout(() => setExpired(true), Math.max(1, doc.expires_in_seconds) * 1000);
    return () => clearTimeout(timer);
  }, [doc.id, doc.signed_url, doc.expires_in_seconds]);

  const title = `${doc.doc_type} (${doc.mime_type}, ${doc.file_size_bytes} bytes)`;
  const url = doc.signed_url;
  const isImage = doc.mime_type.startsWith("image/");
  const isPdf = doc.mime_type === "application/pdf";

  let body;
  if (!url || (!isImage && !isPdf)) {
    body = (
      <div className="alert alert-warning" role="status">
        Document unavailable — refresh links
      </div>
    );
  } else if (expired) {
    body = (
      <div className="alert alert-warning" role="status">
        Links expired
      </div>
    );
  } else if (isImage) {
    body = <img className="doc-image" src={url} alt={doc.doc_type} />;
  } else {
    body = (
      <div>
        <iframe className="doc-frame" src={url} title={`${doc.doc_type} document`} />
        <div>
          <a href={url} target="_blank" rel="noopener noreferrer">
            Open in new tab
          </a>
        </div>
      </div>
    );
  }

  return (
    <div className="card" data-testid={`doc-${doc.id}`} style={{ marginBottom: 12 }}>
      <div style={{ fontWeight: 600, marginBottom: 8 }}>{title}</div>
      {body}
      <div className="field-hint" style={{ marginTop: 8 }}>
        {url
          ? `Link valid for ${doc.expires_in_seconds} seconds after loading.`
          : "No signed link available."}
      </div>
      {(expired || !url) && (
        <button type="button" className="btn btn-secondary" onClick={onRefresh}>
          Refresh links
        </button>
      )}
    </div>
  );
}

function EvidenceItemCard({
  item,
  onRefresh,
}: {
  item: AdminEvidenceLinkItem;
  onRefresh: () => void;
}) {
  const remaining = useSignedLinkCountdown(
    item.id,
    item.signed_url,
    item.expires_in_seconds || 300,
  );
  const url = item.signed_url;
  const isImage = item.mime_type.startsWith("image/");
  const isPdf = item.mime_type === "application/pdf";
  const expired = Boolean(url) && remaining <= 0;

  let body;
  if (!url || (!isImage && !isPdf)) {
    body = (
      <div className="alert alert-warning" role="status">
        Evidence unavailable — refresh links
      </div>
    );
  } else if (expired) {
    body = (
      <div className="alert alert-warning" role="status">
        Links expired
      </div>
    );
  } else if (isImage) {
    body = (
      <div>
        <img className="doc-image" src={url} alt={`Evidence (${item.mime_type})`} />
        <div style={{ marginTop: 6 }}>
          <a href={url} target="_blank" rel="noopener noreferrer">
            Open in new tab
          </a>
        </div>
      </div>
    );
  } else {
    body = (
      <div>
        <iframe className="doc-frame" src={url} title={`Evidence (${item.mime_type})`} />
        <div style={{ marginTop: 6 }}>
          <a href={url} target="_blank" rel="noopener noreferrer">
            Open in new tab
          </a>
        </div>
      </div>
    );
  }

  return (
    <div className="card" data-testid={`evidence-${item.id}`} style={{ marginBottom: 12 }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>
        {item.mime_type} · {item.file_size_bytes} bytes
      </div>
      <div className="field-hint" style={{ marginBottom: 8 }}>
        Uploaded: {item.created_at}
      </div>
      {body}
      <div className="field-hint" style={{ marginTop: 8 }}>
        {url && !expired
          ? `Link expires in ${formatCountdown(remaining)} (${remaining}s)`
          : url
            ? "Signed link expired."
            : "No signed link available."}
      </div>
      <div style={{ marginTop: 8 }}>
        <button type="button" className="btn btn-secondary" onClick={onRefresh}>
          Refresh links
        </button>
      </div>
    </div>
  );
}

export function EvidenceViewer({
  evidenceFiles,
  onRefresh,
}: {
  evidenceFiles: AdminEvidenceLinkItem[];
  onRefresh: () => void;
}) {
  if (evidenceFiles.length === 0) {
    return (
      <p style={{ color: "var(--sw-text-muted)", margin: "8px 0" }}>
        No evidence files attached.
      </p>
    );
  }

  return (
    <div>
      {evidenceFiles.map((item) => (
        <EvidenceItemCard key={item.id} item={item} onRefresh={onRefresh} />
      ))}
    </div>
  );
}

export function SignedImagePreview({
  idKey,
  signedUrl,
  alt,
  expiresInSeconds = 300,
  onRefresh,
}: {
  idKey: string;
  signedUrl: string | null;
  alt: string;
  expiresInSeconds?: number;
  onRefresh: () => void;
}) {
  const remaining = useSignedLinkCountdown(idKey, signedUrl, expiresInSeconds);
  const expired = Boolean(signedUrl) && remaining <= 0;

  return (
    <div className="card" data-testid={`signed-image-${idKey}`} style={{ marginBottom: 12 }}>
      {!signedUrl ? (
        <div className="alert alert-warning" role="status">
          Evidence image unavailable — refresh links
        </div>
      ) : expired ? (
        <div className="alert alert-warning" role="status">
          Links expired
        </div>
      ) : (
        <div>
          <img className="doc-image" src={signedUrl} alt={alt} />
          <div style={{ marginTop: 6 }}>
            <a href={signedUrl} target="_blank" rel="noopener noreferrer">
              Open in new tab
            </a>
          </div>
        </div>
      )}
      <div className="field-hint" style={{ marginTop: 8 }}>
        {signedUrl && !expired
          ? `Link expires in ${formatCountdown(remaining)} (${remaining}s)`
          : signedUrl
            ? "Signed link expired."
            : "No signed link available."}
      </div>
      <div style={{ marginTop: 8 }}>
        <button type="button" className="btn btn-secondary" onClick={onRefresh}>
          Refresh links
        </button>
      </div>
    </div>
  );
}
