import React, { useEffect, useState } from "react";
import { bucketApi } from "./services/bucketApi";
import OverviewPanel from "./components/OverviewPanel";
import ArtifactsPanel from "./components/ArtifactsPanel";
import IntegrityPanel from "./components/IntegrityPanel";
import "./App.css";

const VM_BASE_URL = "http://163.128.209.18:8012";

export default function App() {
  const [refreshSignal, setRefreshSignal] = useState(0);

  const [healthRes, setHealthRes] = useState(null);
  const [statsRes, setStatsRes] = useState(null);
  const [schemaRes, setSchemaRes] = useState(null);
  const [certRes, setCertRes] = useState(null);
  const [loading, setLoading] = useState(false);

  const loadOverview = async () => {
    setLoading(true);
    const [h, st, sc, ce] = await Promise.all([
      bucketApi.getHealth(VM_BASE_URL),
      bucketApi.getStorageStats(VM_BASE_URL),
      bucketApi.getSchemaInfo(VM_BASE_URL),
      bucketApi.getCertification(VM_BASE_URL),
    ]);
    setHealthRes(h);
    setStatsRes(st);
    setSchemaRes(sc);
    setCertRes(ce);
    setLoading(false);
  };

  useEffect(() => {
    loadOverview();
  }, [refreshSignal]);

  const handleRefresh = () => {
    setRefreshSignal((s) => s + 1);
  };

  return (
    <div className="console-shell">
      <header className="console-header">
        <div>
          <h1>BHIV Bucket — Operations &amp; Observability Console</h1>
          <p className="subtitle">
            Target: <code>{VM_BASE_URL}</code>
          </p>
        </div>
        <div className="header-controls">
          <button type="button" onClick={handleRefresh} disabled={loading}>
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </header>

      <main className="console-main panel-stack">
        <section>
          <h2>System Overview</h2>
          <OverviewPanel
            healthRes={healthRes}
            statsRes={statsRes}
            schemaRes={schemaRes}
            certRes={certRes}
            loading={loading}
          />
        </section>

        <section>
          <h2>Artifacts &amp; Evidence</h2>
          <ArtifactsPanel baseUrl={VM_BASE_URL} refreshSignal={refreshSignal} />
        </section>

        <section>
          <h2>Integrity &amp; Replay</h2>
          <IntegrityPanel baseUrl={VM_BASE_URL} />
        </section>
      </main>
    </div>
  );
}
