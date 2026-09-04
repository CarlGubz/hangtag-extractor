import { useEffect, useState } from "react";
import MultiPagePanel from "./components/MultiPagePanel";
import PageRecordsTable from "./components/PageRecordsTable";
import { fetchPageExtractions } from "./api";
import type { PageExtractionCsvRow } from "./types";

export default function App() {
  const [pageRecords, setPageRecords] = useState<PageExtractionCsvRow[]>([]);

  async function loadPageRecords() {
    try {
      const res = await fetchPageExtractions();
      setPageRecords(res.records);
    } catch {
      /* table just stays as-is on a transient error */
    }
  }

  useEffect(() => {
    loadPageRecords();
  }, []);

  return (
    <div className="app">
      <header className="masthead">
        <div>
          <div className="eyebrow">Product Ops · SKU capture</div>
          <h1>Hangtag SKU Extractor</h1>
        </div>
      </header>

      <MultiPagePanel onScanned={loadPageRecords} />

      <PageRecordsTable records={pageRecords} onRefresh={loadPageRecords} />
    </div>
  );
}
