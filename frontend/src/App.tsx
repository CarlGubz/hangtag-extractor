import { useEffect, useState } from "react";
import UploadPanel from "./components/UploadPanel";
import ResultPanel from "./components/ResultPanel";
import RecordsTable from "./components/RecordsTable";
import { extractSku, fetchRecords } from "./api";
import type { SkuRecord, UploadResponse } from "./types";

export default function App() {
  const [result, setResult] = useState<UploadResponse | null>(null);
  const [records, setRecords] = useState<SkuRecord[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadRecords() {
    try {
      const res = await fetchRecords();
      setRecords(res.records);
    } catch {
      /* table just stays as-is on a transient error */
    }
  }

  useEffect(() => {
    loadRecords();
  }, []);

  async function handleExtract(file: File) {
    setBusy(true);
    setError(null);
    try {
      const res = await extractSku(file);
      setResult(res);
      await loadRecords();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const sources = result?.comparison.sources_checked ?? [];

  return (
    <div className="app">
      <header className="masthead">
        <div>
          <div className="eyebrow">Product Ops · SKU capture</div>
          <h1>Hangtag SKU Extractor</h1>
        </div>
        <div className="sources">
          reference sources
          <br />
          <b>{sources.length > 0 ? sources.join(" · ") : "loaded on first upload"}</b>
        </div>
      </header>

      <div className="grid">
        <UploadPanel onExtract={handleExtract} busy={busy} error={error} />
        <ResultPanel result={result} />
      </div>

      <RecordsTable records={records} onRefresh={loadRecords} />
    </div>
  );
}
