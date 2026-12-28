import React from "react";

const STATE_STYLES = {
  HEALTHY: "badge badge-healthy",
  DEGRADED: "badge badge-degraded",
  FAILED: "badge badge-failed",
  STALE: "badge badge-stale",
  UNKNOWN: "badge badge-unknown",
  NOT_AVAILABLE: "badge badge-unavailable",
};

export function StatusBadge({ state }) {
  const normalized = (state || "UNKNOWN").toUpperCase();
  const cls = STATE_STYLES[normalized] || STATE_STYLES.UNKNOWN;
  return <span className={cls}>{normalized}</span>;
}

export function ProvenanceFooter({ sourceEndpoint, observedAt, error }) {
  const timeStr = observedAt ? new Date(observedAt).toLocaleTimeString() : "—";
  return (
    <div className="provenance-footer">
      <span>Source: <code>{sourceEndpoint || "—"}</code></span>
      <span>Observed: {timeStr}</span>
      {error && <span className="provenance-error">Error: {error}</span>}
    </div>
  );
}
