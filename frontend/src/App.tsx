import { useEffect, useState } from "react";
import MultiPagePanel from "./components/MultiPagePanel";
import PageRecordsTable from "./components/PageRecordsTable";
import ApparelPanel from "./components/ApparelPanel";
import ApparelRecordsTable from "./components/ApparelRecordsTable";
import LiveApparelScanPanel from "./components/LiveApparelScanPanel";
import { fetchPageExtractions, fetchApparelPageExtractions } from "./api";
import type { PageExtractionCsvRow, ApparelPageExtractionCsvRow } from "./types";

export default function App() {
  const [pageRecords, setPageRecords] = useState<PageExtractionCsvRow[]>([]);
  const [apparelRecords, setApparelRecords] = useState<ApparelPageExtractionCsvRow[]>([]);

  async function loadPageRecords() {
    try {
      const res = await fetchPageExtractions();
      setPageRecords(res.records);
    } catch {
      /* table just stays as-is on a transient error */
    }
  }

  async function loadApparelRecords() {
    try {
      const res = await fetchApparelPageExtractions();
      setApparelRecords(res.records);
    } catch {
      /* table just stays as-is on a transient error */
    }
  }

  useEffect(() => {
    loadPageRecords();
    loadApparelRecords();
  }, []);

  return (
    <div className="app">
      <header className="masthead">
        <div>
          <div className="eyebrow">Product Ops · SKU capture</div>
          <h1>Hangtag Checker</h1>
        </div>
      </header>

      <div className="eyebrow" style={{ marginBottom: 8 }}>Bags</div>
      <MultiPagePanel onScanned={loadPageRecords} />
      <PageRecordsTable records={pageRecords} onRefresh={loadPageRecords} />

      <div className="eyebrow" style={{ margin: "32px 0 8px" }}>Apparel</div>
      <ApparelPanel onScanned={loadApparelRecords} />
      <LiveApparelScanPanel onScanned={loadApparelRecords} />
      <ApparelRecordsTable records={apparelRecords} onRefresh={loadApparelRecords} />
    </div>
  );
}
