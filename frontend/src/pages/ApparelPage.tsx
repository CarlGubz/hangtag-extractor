import { useEffect, useState } from "react";
import PageShell from "./PageShell";
import ApparelPanel from "../components/ApparelPanel";
import ApparelRecordsTable from "../components/ApparelRecordsTable";
import { fetchApparelPageExtractions } from "../api";
import type { ApparelPageExtractionCsvRow } from "../types";
import { ApparelIcon } from "../icons";

export default function ApparelPage() {
  const [records, setRecords] = useState<ApparelPageExtractionCsvRow[]>([]);

  async function load() {
    try {
      const res = await fetchApparelPageExtractions();
      setRecords(res.records);
    } catch {
      /* table just stays as-is on a transient error */
    }
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <PageShell
      accent="apparel"
      eyebrow="Product Ops · SKU capture"
      title="Apparel"
      lede="Upload a multi-page hangtag PDF (one page per size/colour variant) and check every field — SIZE included — against the POS masterlist."
      icon={<ApparelIcon />}
    >
      <ApparelPanel onScanned={load} />
      <ApparelRecordsTable records={records} onRefresh={load} />
    </PageShell>
  );
}
