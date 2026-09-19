import { useEffect, useState } from "react";
import PageShell from "./PageShell";
import MultiPagePanel from "../components/MultiPagePanel";
import PageRecordsTable from "../components/PageRecordsTable";
import { fetchPageExtractions } from "../api";
import type { PageExtractionCsvRow } from "../types";
import { BagIcon } from "../icons";

export default function BagsPage() {
  const [records, setRecords] = useState<PageExtractionCsvRow[]>([]);

  async function load() {
    try {
      const res = await fetchPageExtractions();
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
      accent="bags"
      eyebrow="Product Ops · SKU capture"
      title="Bags"
      lede="Upload a multi-page hangtag PDF (one page per colour variant) and check every field against the POS masterlist."
      icon={<BagIcon />}
    >
      <MultiPagePanel onScanned={load} />
      <PageRecordsTable records={records} onRefresh={load} />
    </PageShell>
  );
}
