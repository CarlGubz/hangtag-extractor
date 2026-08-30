import type { SkuRecord } from "../types";

interface Props {
  records: SkuRecord[];
  onRefresh: () => void;
}

function when(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString();
}

export default function RecordsTable({ records, onRefresh }: Props) {
  return (
    <div className="records">
      <div className="records-head">
        <h2>Stored extractions · {records.length}</h2>
        <button className="btn secondary" style={{ width: "auto", marginTop: 0 }} onClick={onRefresh}>
          Refresh
        </button>
      </div>

      <table>
        <thead>
          <tr>
            <th>SKU</th>
            <th>Status</th>
            <th>Validation</th>
            <th className="hide-sm">Full code</th>
            <th className="hide-sm">Source file</th>
            <th className="hide-sm">Method</th>
            <th>When</th>
          </tr>
        </thead>
        <tbody>
          {records.length === 0 ? (
            <tr>
              <td className="empty-row" colSpan={7}>
                Nothing stored yet. Upload a hangtag to get started.
              </td>
            </tr>
          ) : (
            records.map((r) => (
              <tr key={r.id ?? `${r.sku}-${r.extracted_at}`}>
                <td className="mono">{r.sku ?? "—"}</td>
                <td>
                  <span className={`badge ${r.match_status}`}>
                    <span className="dot" />
                    {r.match_status}
                  </span>
                </td>
                <td>
                  <span className={`badge ${r.validation_status}`}>
                    <span className="dot" />
                    {r.validation_status}
                  </span>
                </td>
                <td className="mono hide-sm">{r.full_line ?? "—"}</td>
                <td className="hide-sm">{r.source_filename ?? "—"}</td>
                <td className="mono hide-sm">{r.method}</td>
                <td>{when(r.extracted_at)}</td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
