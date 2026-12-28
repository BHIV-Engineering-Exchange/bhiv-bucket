import React, { useEffect, useState } from "react";
import { bucketApi, getFreshnessState } from "../services/bucketApi";
import { StatusBadge, ProvenanceFooter } from "./StatusBadge";

export default function ArtifactsPanel({ baseUrl, refreshSignal }) {
  const [limit, setLimit] = useState(20);
  const [offset, setOffset] = useState(0);
  const [traceFilter, setTraceFilter] = useState("");
  const [lookupId, setLookupId] = useState("");
  const [listRes, setListRes] = useState(null);
  const [selected, setSelected] = useState(null);
  const [lookupRes, setLookupRes] = useState(null);
  const [loading, setLoading] = useState(false);

  const loadList = async (opts = {}) => {
    setLoading(true);
    const res = await bucketApi.listArtifacts(baseUrl, {
      limit: opts.limit ?? limit,
      offset: opts.offset ?? offset,
      traceId: opts.traceId ?? traceFilter,
    });
    setListRes(res);
    setLoading(false);
  };

  useEffect(() => {
    loadList();
  }, [baseUrl, offset, limit, refreshSignal]);

  const handleLookup = async (e) => {
    e.preventDefault();
    if (!lookupId.trim()) return;
    setLoading(true);
    const res = await bucketApi.getArtifact(baseUrl, lookupId);
    setLookupRes(res);
    if (res.ok && res.data?.artifact) {
      setSelected(res.data.artifact);
    }
    setLoading(false);
  };

  const handleTraceSearch = (e) => {
    e.preventDefault();
    setOffset(0);
    loadList({ offset: 0, traceId: traceFilter });
  };

  const artifacts = listRes?.data?.artifacts || [];
  const total = listRes?.data?.total ?? 0;

  return (
    <div className="panel-stack">
      <section className="card">
        <div className="card-header">
          <h3>Artifact Lookup &amp; Trace Filter</h3>
          <StatusBadge state={getFreshnessState(listRes?.observedAt, !listRes?.ok, Boolean(listRes?.data))} />
        </div>
        <div className="toolbar">
          <form onSubmit={handleLookup} className="inline-form">
            <input
              type="text"
              placeholder="Lookup by artifact_id..."
              value={lookupId}
              onChange={(e) => setLookupId(e.target.value)}
            />
            <button type="submit" disabled={loading || !lookupId.trim()}>Find Artifact</button>
          </form>
          <form onSubmit={handleTraceSearch} className="inline-form">
            <input
              type="text"
              placeholder="Filter by trace_id..."
              value={traceFilter}
              onChange={(e) => setTraceFilter(e.target.value)}
            />
            <button type="submit" disabled={loading}>Filter Trace</button>
            {traceFilter && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setTraceFilter("");
                  setOffset(0);
                  loadList({ offset: 0, traceId: "" });
                }}
              >
                Clear
              </button>
            )}
          </form>
        </div>
        {lookupRes && !lookupRes.ok && (
          <p className="error-text">Lookup failed: {lookupRes.error}</p>
        )}
      </section>

      <section className="card">
        <div className="card-header">
          <h3>Artifacts ({artifacts.length} shown{total ? ` / ${total.toLocaleString()} total` : ""})</h3>
          <div className="pagination">
            <button
              type="button"
              className="btn-secondary"
              disabled={loading || offset === 0 || Boolean(traceFilter)}
              onClick={() => setOffset(Math.max(0, offset - limit))}
            >
              Prev
            </button>
            <span>Offset {offset}</span>
            <button
              type="button"
              className="btn-secondary"
              disabled={loading || artifacts.length < limit || Boolean(traceFilter)}
              onClick={() => setOffset(offset + limit)}
            >
              Next
            </button>
          </div>
        </div>

        {loading && !listRes ? (
          <p className="muted">Loading artifacts...</p>
        ) : !listRes?.ok ? (
          <p className="error-text">Failed to load artifacts: {listRes?.error}</p>
        ) : artifacts.length === 0 ? (
          <p className="muted">No artifacts found.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Artifact ID</th>
                  <th>Trace ID</th>
                  <th>Type</th>
                  <th>Source Module</th>
                  <th>Timestamp (UTC)</th>
                  <th>Parent Hash</th>
                </tr>
              </thead>
              <tbody>
                {artifacts.map((art) => (
                  <tr
                    key={art.artifact_id}
                    className={selected?.artifact_id === art.artifact_id ? "row-selected" : ""}
                    onClick={() => setSelected(art)}
                  >
                    <td><code>{art.artifact_id}</code></td>
                    <td><code>{art.trace_id || "—"}</code></td>
                    <td>{art.artifact_type}</td>
                    <td>{art.source_module_id}</td>
                    <td>{art.timestamp_utc || "—"}</td>
                    <td><code className="hash-short">{art.parent_hash ? `${art.parent_hash.slice(0, 12)}...` : "null"}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ProvenanceFooter
          sourceEndpoint={listRes?.sourceEndpoint || "GET /bucket/artifacts"}
          observedAt={listRes?.observedAt}
          error={listRes?.error}
        />
      </section>

      {selected && (
        <section className="card">
          <div className="card-header">
            <h3>Evidence Inspector: <code>{selected.artifact_id}</code></h3>
            <button type="button" className="btn-secondary" onClick={() => setSelected(null)}>Close</button>
          </div>
          <pre className="json-view">{JSON.stringify(selected, null, 2)}</pre>
        </section>
      )}
    </div>
  );
}
