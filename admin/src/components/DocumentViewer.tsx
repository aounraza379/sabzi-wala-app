import { useEffect, useState } from "react";
import type { VerificationDocument } from "../types/admin";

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
