import type { ApparelPageExtractionCsvRow } from "../types";

interface Props {
  records: ApparelPageExtractionCsvRow[];
  onRefresh: () => void;
}

function when(iso: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString();
}

function isTrue(v: string): boolean {
  return v === "True" || v === "true";
}

// History for the live camera-scan check (POST /api/scan-apparel-barcode) —
// its own table, same row shape as ApparelRecordsTable but backed by its own
// CSV/endpoint, kept separate from the apparel PDF upload history.
export default function LiveApparelScanRecordsTable({ records, onRefresh }: Props) {
  return (
    <div className="records">
      <div className="records-head">
        <h2>Scanned hangtag barcode history · {records.length}</h2>
        <button className="btn secondary" style={{ width: "auto", marginTop: 0 }} onClick={onRefresh}>
          Refresh
        </button>
      </div>

      <div className="mp-table-wrap">
        <table>
          <thead>
            <tr>
              <th>DEP_DESC</th>
              <th>SRP</th>
              <th className="hide-sm">ITEM NAME</th>
              <th>SIZE</th>
              <th>COLOR</th>
              <th>BRD_CODE</th>
              <th className="hide-sm">SUP_CODE</th>
              <th>Status</th>
              <th className="hide-sm">Barcode</th>
              <th>When</th>
              <th>Reasoning</th>
            </tr>
          </thead>
          <tbody>
            {records.length === 0 ? (
              <tr>
                <td className="empty-row" colSpan={11}>
                  Nothing checked yet. Use "Check tag" above to get started.
                </td>
              </tr>
            ) : (
              // Each field's cell turns red on its own mismatch against the POS
              // masterlist — BRD_CODE only turns red when the code itself isn't
              // found in the masterlist at all.
              records.map((r) => (
                <tr key={r.id}>
                  <td className={isTrue(r.dep_desc_match) ? "" : "mp-bad"}>{r.DEP_DESC || "—"}</td>
                  <td className={isTrue(r.srp_match) ? "" : "mp-bad"}>{r.SRP || "—"}</td>
                  <td className={`mono hide-sm ${isTrue(r.item_name_match) ? "" : "mp-bad"}`}>{r["ITEM NAME"] || "—"}</td>
                  <td className={isTrue(r.size_match) ? "" : "mp-bad"}>{r.SIZE || "—"}</td>
                  <td className={isTrue(r.color_match) ? "" : "mp-bad"}>{r.COLOR || "—"}</td>
                  <td className={`mono ${isTrue(r.brand_code_matched) ? "" : "mp-bad"}`}>{r.BRD_CODE || "—"}</td>
                  <td className={`mono hide-sm ${isTrue(r.sup_code_match) ? "" : "mp-bad"}`}>{r.SUP_CODE || "—"}</td>
                  <td>
                    <span className={`badge ${isTrue(r.all_checks_passed) ? "passed" : "failed"}`}>
                      <span className="dot" />
                      {isTrue(r.all_checks_passed) ? "passed" : "failed"}
                    </span>
                  </td>
                  <td className="mono hide-sm">{r.full_line || "—"}</td>
                  <td>{when(r.extracted_at)}</td>
                  {/* AI second opinion on *why* a failed row failed (see
                      ai_review.py) — blank for a passed row, always. */}
                  <td className="reasoning-cell">{r.reasoning || ""}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
