import { useRef, useState } from "react";
import { extractApparelPages } from "../api";
import type { MultiPageApparelExtractionResponse } from "../types";

interface Props {
  onScanned?: () => void;
}

export default function ApparelPanel({ onScanned }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<MultiPageApparelExtractionResponse | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function pick(f: File | undefined | null) {
    if (f && f.name.toLowerCase().endsWith(".pdf")) setFile(f);
  }

  async function scan() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const res = await extractApparelPages(file);
      setResult(res);
      onScanned?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card multipage">
      <h2>Scan apparel hangtag PDF</h2>
      <p className="result-empty">
        For apparel tags (one page per size/color variant) — scans every page's DEP_DESC / SRP / ITEM
        NAME / SIZE / COLOR / BRD_CODE / SUP_CODE and checks each against the POS masterlist, SIZE via
        the SIZE reference CSV.
      </p>

      <div
        className={`dropzone${drag ? " drag" : ""}`}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          pick(e.dataTransfer.files?.[0]);
        }}
      >
        <div className="dz-title">Drop an apparel hangtag PDF here</div>
        <div className="dz-sub">or click to browse</div>
        {file && <div className="dz-file">{file.name}</div>}
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf"
          hidden
          onChange={(e) => pick(e.target.files?.[0])}
        />
      </div>

      <button className="btn" disabled={!file || busy} onClick={scan}>
        {busy ? "Scanning pages…" : "Scan All Pages"}
      </button>

      {error && <div className="error">{error}</div>}

      {result && (
        <div className="mp-result">
          <div className="mp-summary">
            <span>
              {result.pages_scanned} of {result.pages_total} page(s) scanned
              {result.filename_date_code && (
                <>
                  {" "}
                  · filename date code <span className="mono">{result.filename_date_code}</span>
                </>
              )}
            </span>
            <span className={`badge ${result.all_rows_passed ? "passed" : "failed"}`}>
              <span className="dot" />
              {result.all_rows_passed ? "All rows passed" : "Some rows failed"}
            </span>
          </div>

          {result.warnings.length > 0 && (
            <div className="warn">
              {result.warnings.map((w, i) => (
                <div key={i}>! {w}</div>
              ))}
            </div>
          )}

          <div className="mp-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Page</th>
                  <th>DEP_DESC</th>
                  <th>SRP</th>
                  <th className="hide-sm">ITEM NAME</th>
                  <th>SIZE</th>
                  <th>COLOR</th>
                  <th>BRD_CODE</th>
                  <th className="hide-sm">SUP_CODE</th>
                  <th className="hide-sm">Filename date code</th>
                  <th>Status</th>
                  <th>Reasoning</th>
                </tr>
              </thead>
              <tbody>
                {/* Each field's cell turns red on its own mismatch against the POS
                    masterlist — BRD_CODE only turns red when the code itself isn't
                    found in the masterlist at all. */}
                {result.rows.map(({ row, validation }) => (
                  <tr key={row.page_number}>
                    <td>{row.page_number}</td>
                    <td className={validation.dep_desc_match ? "" : "mp-bad"}>{row.dep_desc ?? "—"}</td>
                    <td className={validation.srp_match ? "" : "mp-bad"}>{row.srp ?? "—"}</td>
                    <td className={`mono hide-sm ${validation.item_name_match ? "" : "mp-bad"}`}>
                      {row.item_name ?? "—"}
                    </td>
                    <td className={validation.size_match ? "" : "mp-bad"}>{row.size ?? "—"}</td>
                    <td className={validation.color_match ? "" : "mp-bad"}>{row.color ?? "—"}</td>
                    <td className={`mono ${validation.brand_code_matched ? "" : "mp-bad"}`}>
                      {row.brd_code ?? "—"}
                    </td>
                    <td className={`mono hide-sm ${validation.sup_code_match ? "" : "mp-bad"}`}>
                      {row.sup_code ?? "—"}
                    </td>
                    <td className={`mono hide-sm ${validation.filename_date_code_match ? "" : "mp-bad"}`}>
                      {row.sku_segment ?? "—"}
                      {validation.filename_date_code && ` (filename: ${validation.filename_date_code})`}
                    </td>
                    <td>
                      <span className={`badge ${validation.all_checks_passed ? "passed" : "failed"}`}>
                        <span className="dot" />
                        {validation.all_checks_passed ? "passed" : "failed"}
                      </span>
                    </td>
                    {/* AI second opinion on *why* a failed row failed (see
                        ai_review.py) — blank for a passed row, always. */}
                    <td className="reasoning-cell">{validation.reasoning}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {result.rows.some((r) => r.validation.issues.length > 0) && (
            <div className="warn mp-issues">
              {result.rows
                .filter((r) => r.validation.issues.length > 0)
                .map((r) => (
                  <div key={r.row.page_number}>
                    Page {r.row.page_number}: {r.validation.issues.join(" ")}
                  </div>
                ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
