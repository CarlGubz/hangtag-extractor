import { useEffect, useState } from "react";
import PageShell from "./PageShell";
import LiveApparelScanPanel from "../components/LiveApparelScanPanel";
import LiveApparelScanRecordsTable from "../components/LiveApparelScanRecordsTable";
import { fetchLiveApparelScans } from "../api";
import type { ApparelPageExtractionCsvRow } from "../types";
import { ScannerIcon } from "../icons";

export default function BarcodeScannerPage() {
  const [records, setRecords] = useState<ApparelPageExtractionCsvRow[]>([]);

  async function load() {
    try {
      const res = await fetchLiveApparelScans();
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
      accent="scanner"
      eyebrow="Product Ops · SKU capture"
      title="Barcode Scanner"
      lede="No PDF needed — scan a single physical hangtag's barcode with your camera, fill in the rest from the POS masterlist, and check it on the spot."
      icon={<ScannerIcon />}
    >
      <LiveApparelScanPanel onScanned={load} />
      <LiveApparelScanRecordsTable records={records} onRefresh={load} />
    </PageShell>
  );
}
