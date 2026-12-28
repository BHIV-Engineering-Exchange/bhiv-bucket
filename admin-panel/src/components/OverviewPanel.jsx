import React from "react";
import { StatusBadge, ProvenanceFooter } from "./StatusBadge";
import { getFreshnessState } from "../services/bucketApi";

function mapServiceState(val) {
  if (!val) return "UNKNOWN";
  const v = String(val).toLowerCase();
  if (v === "connected" || v === "active" || v === "healthy") return "HEALTHY";
  if (v === "degraded") return "DEGRADED";
  if (v === "disconnected" || v === "inactive" || v === "unavailable") return "NOT_AVAILABLE";
  return "UNKNOWN";
}

export default function OverviewPanel({ healthRes, statsRes, schemaRes, certRes, loading }) {
  const health = healthRes?.data;
  const stats = statsRes?.data?.statistics;
  const schema = schemaRes?.data;
  const cert = certRes?.data;

  const overallState = healthRes
    ? healthRes.ok
      ? health?.status === "healthy"
        ? "HEALTHY"
        : "DEGRADED"
      : "FAILED"
    : "UNKNOWN";

  const services = health?.services || {};

  return (
    <div className="panel-grid">
      <section className="card">
        <div className="card-header">
          <h3>System Health &amp; Dependencies</h3>
          <StatusBadge state={overallState} />
        </div>
        {loading && !healthRes ? (
          <p className="muted">Loading health telemetry...</p>
        ) : !healthRes?.ok ? (
          <p className="error-text">Unable to reach /health: {healthRes?.error || "Unknown error"}</p>
        ) : (
          <div className="kv-list">
            <div className="kv-row"><span>Bucket Version</span><strong>{health.bucket_version || "—"}</strong></div>
            <div className="kv-row"><span>API Status</span><strong>{health.status}</strong></div>
            <div className="kv-row"><span>Append-Only Storage</span><StatusBadge state={mapServiceState(services.append_only_storage)} /></div>
            <div className="kv-row"><span>MongoDB (Audit/Store)</span><StatusBadge state={mapServiceState(services.mongodb)} /></div>
            <div className="kv-row"><span>Audit Middleware</span><StatusBadge state={mapServiceState(services.audit_middleware)} /></div>
            <div className="kv-row"><span>Redis</span><StatusBadge state={mapServiceState(services.redis)} /></div>
            <div className="kv-row"><span>Constitutional Enforcement</span><StatusBadge state={mapServiceState(services.constitutional_enforcement)} /></div>
          </div>
        )}
        <ProvenanceFooter
          sourceEndpoint={healthRes?.sourceEndpoint || "GET /health"}
          observedAt={healthRes?.observedAt}
          error={healthRes?.error}
        />
      </section>

      <section className="card">
        <div className="card-header">
          <h3>Storage &amp; Hash Chain State</h3>
          <StatusBadge state={getFreshnessState(statsRes?.observedAt, !statsRes?.ok, Boolean(stats))} />
        </div>
        {loading && !statsRes ? (
          <p className="muted">Loading storage stats...</p>
        ) : !statsRes?.ok || !stats ? (
          <p className="error-text">Storage stats unavailable: {statsRes?.error || "No data"}</p>
        ) : (
          <div className="kv-list">
            <div className="kv-row">
              <span>Artifact Count</span>
              <strong>
                {stats.artifact_count === 0 ? "0 (Empty Chain)" : stats.artifact_count.toLocaleString()}
              </strong>
            </div>
            <div className="kv-row"><span>Active Backend</span><strong>{stats.backend || (stats.storage_path === "mongodb" ? "mongodb" : "file")}</strong></div>
            <div className="kv-row"><span>Storage Path</span><code>{stats.storage_path}</code></div>
            <div className="kv-row"><span>Log / Collection Size</span><strong>{stats.log_file_size_mb} MB ({stats.log_file_size_bytes?.toLocaleString()} B)</strong></div>
            <div className="kv-row">
              <span>Latest Hash</span>
              <code className="hash-code">{stats.last_hash || "null (genesis)"}</code>
            </div>
          </div>
        )}
        <ProvenanceFooter
          sourceEndpoint={statsRes?.sourceEndpoint || "GET /bucket/storage-stats"}
          observedAt={statsRes?.observedAt}
          error={statsRes?.error}
        />
      </section>

      <section className="card card-wide">
        <div className="card-header">
          <h3>Envelope Schema &amp; Certification</h3>
          <StatusBadge state={getFreshnessState(schemaRes?.observedAt, !schemaRes?.ok, Boolean(schema))} />
        </div>
        {!schemaRes?.ok || !schema ? (
          <p className="error-text">Schema info unavailable: {schemaRes?.error || "No data"}</p>
        ) : (
          <div className="kv-list">
            <div className="kv-row"><span>Schema Version</span><strong>{schema.schema_version}</strong></div>
            <div className="kv-row"><span>Max Payload Size</span><strong>{schema.max_payload_size_mb} MB</strong></div>
            <div className="kv-row"><span>Required Fields</span><code>{schema.required_fields?.join(", ")}</code></div>
            <div className="kv-row"><span>Allowed Envelope Fields</span><code>{schema.allowed_envelope_fields?.join(", ")}</code></div>
            {cert && (
              <div className="kv-row"><span>Certification</span><strong>{cert.certification} ({cert.status})</strong></div>
            )}
          </div>
        )}
        <ProvenanceFooter
          sourceEndpoint={schemaRes?.sourceEndpoint || "GET /bucket/schema-info"}
          observedAt={schemaRes?.observedAt}
          error={schemaRes?.error}
        />
      </section>
    </div>
  );
}
