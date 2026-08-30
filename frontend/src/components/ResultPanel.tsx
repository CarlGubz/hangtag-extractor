import type { UploadResponse } from "../types";

interface Props {
  result: UploadResponse | null;
}

const STATUS_TEXT: Record<string, string> = {
  matched: "In reference data",
  unmatched: "Not in reference data",
  no_sku: "No SKU detected",
};

export default function ResultPanel({ result }: Props) {
  if (!result) {
    return (
      <div className="card">
        <h2>Result</h2>
        <p className="result-empty">Upload a hangtag to see the extracted SKU and how it compares to your reference data.</p>
      </div>
    );
  }

  const { extraction, comparison, validation, record } = result;
  const status = record.match_status;

  const checks = [
    {
      label: "Brand code in POS masterlist",
      value: validation.brand_code ?? "—",
      passed: validation.brand_code_matched,
    },
    {
      label: "Price (UPRICE)",
      value: validation.price ?? "—",
      passed: validation.price_found,
    },
    {
      label: "Department (DEP_DESC)",
      value: validation.department ?? "—",
      passed: validation.department_found,
    },
    {
      label: "Color (COLOR)",
      value: validation.color ?? "—",
      passed: validation.color_found,
    },
    {
      label: "Item name (ITEM NAME)",
      value: validation.item_name ?? "—",
      passed: validation.item_name_found,
    },
    {
      label: "SKU segment in filename",
      value: validation.sku_segment ?? "—",
      passed: validation.sku_in_filename,
    },
    {
      label: "Date code in filename",
      value: validation.date_code ?? "—",
      passed: validation.date_code_in_filename,
    },
  ];

  return (
    <div className="card">
      <h2>Result</h2>

      <div className="sku-hero">
        <div className="sku-label">Extracted SKU</div>
        {extraction.sku ? (
          <span className="sku-value">{extraction.sku}</span>
        ) : (
          <span className="sku-value none">Not detected</span>
        )}
      </div>

      <span className={`badge ${status}`}>
        <span className="dot" />
        {STATUS_TEXT[status]}
      </span>

      <div className="kv">
        <div className="kv-row">
          <span className="k">Full code</span>
          <span className="v">{extraction.full_line ?? "—"}</span>
        </div>
        <div className="kv-row">
          <span className="k">Method</span>
          <span className="v">{extraction.method}</span>
        </div>
        <div className="kv-row">
          <span className="k">OCR confidence</span>
          <span className="v">
            {extraction.confidence != null ? `${extraction.confidence}%` : "—"}
          </span>
        </div>
        <div className="kv-row">
          <span className="k">Sources checked</span>
          <span className="v">{comparison.sources_checked.join(", ") || "pos-masterlist-data-tracker.csv" || "—"}</span>
        </div>
      </div>

      <div className="checklist">
        <div className="checklist-head">
          <span className="cap">Barcode checks</span>
          <span className={`badge ${validation.all_checks_passed ? "passed" : "failed"}`}>
            <span className="dot" />
            {validation.all_checks_passed ? "All checks passed" : "Checks failed"}
          </span>
        </div>
        {checks.map((c) => (
          <div className={`check-row ${c.passed ? "ok" : "bad"}`} key={c.label}>
            <span className="check-icon">{c.passed ? "✓" : "✗"}</span>
            <span className="check-label">{c.label}</span>
            <span className="check-value">{c.value}</span>
          </div>
        ))}
        {validation.issues.length > 0 && (
          <div className="warn">
            {validation.issues.map((issue, i) => (
              <div key={i}>! {issue}</div>
            ))}
          </div>
        )}
      </div>

      {/* {extraction.crop_png_b64 && (
        <div className="crop-preview">
          <div className="cap">Detected region</div>
          <img src={extraction.crop_png_b64} alt="Detected green-highlighted region" />
        </div>
      )} */}

      {/* {comparison.matches.map((m, i) => (
        <div className="match-detail" key={`ref-${m.source}-${i}`}>
          <div className="src">{m.source}</div>
          <div className="fields">
            {Object.entries(m.row)
              .map(([k, v]) => `${k}: ${v}`)
              .join("  ·  ")}
          </div>
        </div>
      ))} */}

      {validation.brand_code_matches.map((m, i) => (
        <div className="match-detail" key={`brd-${m.source}-${i}`}>
          <div className="src">{m.source} · BRD_CODE {m.brd_code}</div>
          <div className="fields">
            {Object.entries(m.row)
              .filter(([, v]) => v)
              .map(([k, v]) => `${k}: ${v}`)
              .join("  ·  ")}
          </div>
        </div>
      ))}

      {extraction.warnings.length > 0 && (
        <div className="warn">
          {extraction.warnings.map((w, i) => (
            <div key={i}>! {w}</div>
          ))}
        </div>
      )}
    </div>
  );
}
