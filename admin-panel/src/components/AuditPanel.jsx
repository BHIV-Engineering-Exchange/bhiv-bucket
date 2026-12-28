import React, { useEffect, useState } from "react";
import { bucketApi, getFreshnessState } from "../services/bucketApi";
import { StatusBadge, ProvenanceFooter } from "./StatusBadge";

export default function AuditPanel({ baseUrl, refreshSignal }) {
  const [recentRes, setRecentRes] = useState(null);
  const [failedRes, setFailedRes] = useState(null);
  const [scaleRes, setScaleRes] = useState(null);
  const [constRes, setConstRes] = useState(null);
  const [loading, setLoading] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    const [rec, fail, scale, cons] = await Promise.all([
      bucketApi.getRecentAudit(baseUrl, 20),
      bucketApi.getFailedAudit(baseUrl, 20),
      bucketApi.getScaleStatus(baseUrl),
      bucketApi.getConstitutionalStatus(baseUrl),
    ]);
    setRecentRes(rec);
    setFailedRes(fail);
    setScaleRes(scale);
    setConstRes(cons);
    setLoading(false);
  };

  useEffect(() => {
    loadAll();
  }, [baseUrl, refreshSignal]);

  const recentOps = recentRes?.data?.operations || [];
  const failedOps = failedRes?.data?.failures || [];

  return (
    <div className="panel-stack">
      <div className="panel-grid">
        <section className="card">
          <div className="card-header">
            <h3>Scale &amp; Runtime Metrics</h3>
            <StatusBadge state={getFreshnessState(scaleRes?.observedAt, !scaleRes?.ok, Boolean(scaleRes?.data))} />
          </div>
          {!scaleRes?.ok ? (
            <p className="error-text">Scale metrics unavailable: {scaleRes?.error}</p>
          ) : (
            <div className="kv-list">
              <div className="kv-row"><span>Active Writes</span><strong>{scaleRes.data?.concurrent_writes?.current ?? "—"} / {scaleRes.data?.concurrent_writes?.limit ?? "—"}</strong></div>
              <div className="kv-row"><span>Query p50 / p99</span><strong>{scaleRes.data?.query_performance?.p50_ms ?? 0}ms / {scaleRes.data?.query_performance?.p99_ms ?? 0}ms</strong></div>
              <div className="kv-row"><span>SLA Status</span><strong>{scaleRes.data?.query_performance?.sla_status || "—"}</strong></div>
            </div>
          )}
          <ProvenanceFooter
            sourceEndpoint={scaleRes?.sourceEndpoint || "GET /metrics/scale-status"}
            observedAt={scaleRes?.observedAt}
            error={scaleRes?.error}
          />
        </section>

        <section className="card">
          <div className="card-header">
            <h3>Constitutional Governance</h3>
            <StatusBadge state={getFreshnessState(constRes?.observedAt, !constRes?.ok, Boolean(constRes?.data))} />
          </div>
          {!constRes?.ok ? (
            <p className="error-text">Constitutional status unavailable: {constRes?.error}</p>
          ) : (
            <div className="kv-list">
              <div className="kv-row"><span>Status</span><strong>{constRes.data?.status}</strong></div>
              <div className="kv-row"><span>Boundaries Locked</span><strong>{String(constRes.data?.boundaries_locked)}</strong></div>
              <div className="kv-row"><span>Violations (24h)</span><strong>{constRes.data?.recent_violations_24h ?? 0} (Critical: {constRes.data?.critical_violations_24h ?? 0})</strong></div>
            </div>
          )}
          <ProvenanceFooter
            sourceEndpoint={constRes?.sourceEndpoint || "GET /constitutional/status"}
            observedAt={constRes?.observedAt}
            error={constRes?.error}
          />
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <h3>Recent Audit Operations ({recentOps.length})</h3>
          <StatusBadge state={getFreshnessState(recentRes?.observedAt, !recentRes?.ok, Boolean(recentRes?.data))} />
        </div>
        {loading && !recentRes ? (
          <p className="muted">Loading recent audit entries...</p>
        ) : !recentRes?.ok ? (
          <p className="error-text">Audit recent unavailable: {recentRes?.error}</p>
        ) : recentOps.length === 0 ? (
          <p className="muted">No audit operations recorded.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Operation</th>
                  <th>Artifact ID</th>
                  <th>Requester</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {recentOps.map((op, idx) => (
                  <tr key={op._id || idx}>
                    <td>{op.timestamp || "—"}</td>
                    <td>{op.operation_type}</td>
                    <td><code>{op.artifact_id}</code></td>
                    <td>{op.requester_id}</td>
                    <td><StatusBadge state={op.status === "success" ? "HEALTHY" : "FAILED"} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ProvenanceFooter
          sourceEndpoint={recentRes?.sourceEndpoint || "GET /audit/recent"}
          observedAt={recentRes?.observedAt}
          error={recentRes?.error}
        />
      </section>

      <section className="card">
        <div className="card-header">
          <h3>Failed / Blocked Operations ({failedOps.length})</h3>
          <StatusBadge state={getFreshnessState(failedRes?.observedAt, !failedRes?.ok, Boolean(failedRes?.data))} />
        </div>
        {!failedRes?.ok ? (
          <p className="error-text">Failed audit query error: {failedRes?.error}</p>
        ) : failedOps.length === 0 ? (
          <p className="muted">No failed or blocked operations recorded.</p>
        ) : (
          <pre className="json-view">{JSON.stringify(failedOps, null, 2)}</pre>
        )}
        <ProvenanceFooter
          sourceEndpoint={failedRes?.sourceEndpoint || "GET /audit/failed"}
          observedAt={failedRes?.observedAt}
          error={failedRes?.error}
        />
      </section>
    </div>
  );
}
