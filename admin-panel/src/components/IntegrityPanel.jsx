import React, { useState } from "react";
import { bucketApi, getFreshnessState } from "../services/bucketApi";
import { StatusBadge, ProvenanceFooter } from "./StatusBadge";

const SAMPLE_ENVELOPE = JSON.stringify(
  {
    artifact_id: "dry-run-001",
    trace_id: "trace-dry-run-001",
    timestamp_utc: "2026-12-28T12:00:00Z",
    schema_version: "1.0.0",
    source_module_id: "ops.console",
    artifact_type: "truth_event",
    parent_hash: null,
    payload: { note: "dry-run structure check" },
  },
  null,
  2
);

export default function IntegrityPanel({ baseUrl }) {
  const [replayRes, setReplayRes] = useState(null);
  const [replayLoading, setReplayLoading] = useState(false);

  const [envelopeText, setEnvelopeText] = useState(SAMPLE_ENVELOPE);
  const [structRes, setStructRes] = useState(null);
  const [structLoading, setStructLoading] = useState(false);
  const [parseError, setParseError] = useState(null);

  const runReplay = async () => {
    setReplayLoading(true);
    const res = await bucketApi.validateReplay(baseUrl);
    setReplayRes(res);
    setReplayLoading(false);
  };

  const runStructureCheck = async (e) => {
    e.preventDefault();
    setParseError(null);
    let parsed;
    try {
      parsed = JSON.parse(envelopeText);
    } catch (err) {
      setParseError(`Invalid JSON: ${err.message}`);
      return;
    }
    setStructLoading(true);
    const res = await bucketApi.validateStructure(baseUrl, parsed);
    setStructRes(res);
    setStructLoading(false);
  };

  return (
    <div className="panel-grid">
      <section className="card">
        <div className="card-header">
          <h3>Full-Chain Replay Validation</h3>
          <StatusBadge
            state={
              replayRes
                ? replayRes.ok
                  ? replayRes.data?.valid
                    ? "HEALTHY"
                    : "FAILED"
                  : "FAILED"
                : "UNKNOWN"
            }
          />
        </div>
        <p className="muted">
          Recomputes SHA-256 hashes and verifies <code>parent_hash</code> continuity across the entire log.
          On large logs (e.g., 800k+ artifacts), this is a heavy synchronous scan.
        </p>
        <button type="button" onClick={runReplay} disabled={replayLoading}>
          {replayLoading ? "Validating Chain..." : "Run Replay Validation"}
        </button>

        {replayRes && (
          <div className="result-box">
            {!replayRes.ok ? (
              <p className="error-text">Validation request failed: {replayRes.error}</p>
            ) : (
              <div className="kv-list">
                <div className="kv-row"><span>Chain Valid</span><strong>{String(replayRes.data?.valid)}</strong></div>
                <div className="kv-row"><span>Artifact Count</span><strong>{replayRes.data?.artifact_count?.toLocaleString()}</strong></div>
                <div className="kv-row"><span>Message</span><strong>{replayRes.data?.message}</strong></div>
                {replayRes.data?.errors?.length > 0 && (
                  <pre className="json-view">{JSON.stringify(replayRes.data.errors.slice(0, 20), null, 2)}</pre>
                )}
              </div>
            )}
          </div>
        )}
        <ProvenanceFooter
          sourceEndpoint={replayRes?.sourceEndpoint || "POST /bucket/validate-replay"}
          observedAt={replayRes?.observedAt}
          error={replayRes?.error}
        />
      </section>

      <section className="card">
        <div className="card-header">
          <h3>Dry-Run Structure Validator</h3>
          <StatusBadge state={getFreshnessState(structRes?.observedAt, !structRes?.ok, Boolean(structRes?.data))} />
        </div>
        <form onSubmit={runStructureCheck} className="panel-stack">
          <textarea
            rows={12}
            value={envelopeText}
            onChange={(e) => setEnvelopeText(e.target.value)}
            className="json-input"
          />
          {parseError && <p className="error-text">{parseError}</p>}
          <button type="submit" disabled={structLoading}>
            {structLoading ? "Validating..." : "Validate Structure (No Write)"}
          </button>
        </form>
        {structRes?.ok && (
          <pre className="json-view">{JSON.stringify(structRes.data, null, 2)}</pre>
        )}
        <ProvenanceFooter
          sourceEndpoint={structRes?.sourceEndpoint || "POST /bucket/validate-structure"}
          observedAt={structRes?.observedAt}
          error={structRes?.error}
        />
      </section>
    </div>
  );
}
