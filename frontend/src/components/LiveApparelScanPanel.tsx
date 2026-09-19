import { useEffect, useRef, useState } from "react";
import type { BrowserMultiFormatReader, IScannerControls } from "@zxing/browser";
import { lookupApparelMasterlist, scanApparelBarcode } from "../api";
import type { LiveApparelScanResponse } from "../types";

interface Props {
  onScanned?: () => void;
}

// Checks one physical apparel hangtag on the spot, no PDF: the browser's
// camera decodes the tag's barcode line, and the rest of what's printed on
// the tag (DEP_DESC / SRP / ITEM NAME / SIZE / COLOR, one per line) is typed
// or pasted into the text box below it. Both go to POST /api/scan-apparel-barcode,
// which parses them the same way a page of an apparel PDF is parsed and
// checks the result against the POS masterlist — see apparel_validation.py.
//
// The barcode alone is usually enough to locate the item in the POS
// masterlist (same BRD_CODE lookup the check itself does), so as soon as
// one is scanned/entered, GET /api/apparel-masterlist-lookup fetches what
// the masterlist already knows and fills the text box with it — the user
// then only has to fix whatever's actually different on the physical tag,
// not retype everything from scratch.
export default function LiveApparelScanPanel({ onScanned }: Props) {
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [barcode, setBarcode] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LiveApparelScanResponse | null>(null);
  const [lookupBusy, setLookupBusy] = useState(false);
  const [lookupNote, setLookupNote] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement>(null);
  const readerRef = useRef<BrowserMultiFormatReader | null>(null);
  const controlsRef = useRef<IScannerControls | null>(null);

  async function autofillFromMasterlist(code: string) {
    const trimmed = code.trim();
    if (!trimmed) return;
    setLookupBusy(true);
    setLookupNote(null);
    try {
      const res = await lookupApparelMasterlist(trimmed);
      if (res.found && res.suggested_text) {
        setText(res.suggested_text);
        setLookupNote("Filled in from the POS masterlist — check it against the physical tag and correct anything that's actually different before checking.");
      } else {
        setLookupNote("No masterlist match for this barcode yet — type the tag's text below manually.");
      }
    } catch {
      setLookupNote("Couldn't look up the POS masterlist — type the tag's text below manually.");
    } finally {
      setLookupBusy(false);
    }
  }

  useEffect(() => {
    // Release the camera if the panel unmounts mid-scan.
    return () => controlsRef.current?.stop();
  }, []);

  async function startCamera() {
    setCameraError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Camera not available in this browser — type the barcode below instead.");
      return;
    }
    setCameraOn(true);
    try {
      if (!readerRef.current) {
        // Lazy-loaded so the ~450kB barcode-decoding library only ever
        // downloads for someone who actually opens the camera scanner.
        const { BrowserMultiFormatReader } = await import("@zxing/browser");
        readerRef.current = new BrowserMultiFormatReader();
      }
      const controls = await readerRef.current.decodeFromVideoDevice(
        undefined, // let it pick the environment-facing camera when available
        videoRef.current ?? undefined,
        (found) => {
          if (found) {
            const code = found.getText();
            setBarcode(code);
            controlsRef.current?.stop();
            controlsRef.current = null;
            setCameraOn(false);
            void autofillFromMasterlist(code);
          }
          // A steady stream of "not found" callbacks fires while no barcode
          // is in frame — that's normal, not an error to surface.
        },
      );
      controlsRef.current = controls;
    } catch (e) {
      setCameraOn(false);
      setCameraError(e instanceof Error ? e.message : "Could not start the camera.");
    }
  }

  function stopCamera() {
    controlsRef.current?.stop();
    controlsRef.current = null;
    setCameraOn(false);
  }

  async function check() {
    setBusy(true);
    setError(null);
    try {
      const res = await scanApparelBarcode({ barcode: barcode.trim() || null, text });
      setResult(res);
      onScanned?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const canCheck = (barcode.trim() || text.trim()) && !busy;

  return (
    <div className="card multipage">
      <h2>Check one hangtag live</h2>
      <p className="result-empty">
        No PDF needed — scan the barcode printed on a single apparel hangtag with your camera, type or
        paste the rest of what's printed on it below, then check both against the POS masterlist.
      </p>

      <div className="scan-camera">
        <div className="scan-video-wrap">
          {/* Kept mounted (just hidden) rather than unmounted, so the same
              <video> element is still there for ZXing to attach the stream
              to next time startCamera() runs. */}
          <video ref={videoRef} className="scan-video" hidden={!cameraOn} muted playsInline />
          {!cameraOn && <div className="scan-video-placeholder">Camera preview appears here</div>}
        </div>
        <div className="scan-camera-controls">
          {cameraOn ? (
            <button type="button" className="btn secondary" onClick={stopCamera}>
              Stop camera
            </button>
          ) : (
            <button type="button" className="btn secondary" onClick={startCamera}>
              Scan barcode with camera
            </button>
          )}
          {cameraError && <div className="error">{cameraError}</div>}
        </div>
      </div>

      <label className="field-label" htmlFor="live-barcode">
        Barcode line (scanned automatically above, or type it here)
      </label>
      <div className="scan-barcode-row">
        <input
          id="live-barcode"
          className="text-input mono"
          placeholder="e.g. M-1304-KHA-1-040J2600-SWD122-0001398"
          value={barcode}
          onChange={(e) => setBarcode(e.target.value)}
        />
        <button
          type="button"
          className="btn secondary"
          disabled={!barcode.trim() || lookupBusy}
          onClick={() => void autofillFromMasterlist(barcode)}
        >
          {lookupBusy ? "Looking up…" : "Fill in from masterlist"}
        </button>
      </div>
      {lookupNote && <div className="result-empty scan-lookup-note">{lookupNote}</div>}

      <label className="field-label" htmlFor="live-text">
        Rest of the tag's printed text (DEP_DESC / SRP / ITEM NAME / SIZE / COLOR — one per line, in
        whatever order they're printed; filled in automatically once the barcode resolves to a
        masterlist entry — edit it to match whatever's actually printed on the tag if it doesn't)
      </label>
      <textarea
        id="live-text"
        className="text-input scan-textarea"
        placeholder={"Men's Apparel\nStuart Shorts\nXS\nPHP 1,200\nKhaki"}
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={6}
      />

      <button className="btn" disabled={!canCheck} onClick={check}>
        {busy ? "Checking…" : "Check tag"}
      </button>

      {error && <div className="error">{error}</div>}

      {result && (
        <div className="mp-result">
          <div className="mp-summary">
            <span>Checked against the POS masterlist</span>
            <span className={`badge ${result.validation.all_checks_passed ? "passed" : "failed"}`}>
              <span className="dot" />
              {result.validation.all_checks_passed ? "Passed" : "Failed"}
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
                  <th>DEP_DESC</th>
                  <th>SRP</th>
                  <th className="hide-sm">ITEM NAME</th>
                  <th>SIZE</th>
                  <th>COLOR</th>
                  <th>BRD_CODE</th>
                  <th className="hide-sm">SUP_CODE</th>
                  <th>Status</th>
                  <th>Reasoning</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className={result.validation.dep_desc_match ? "" : "mp-bad"}>
                    {result.row.dep_desc ?? "—"}
                  </td>
                  <td className={result.validation.srp_match ? "" : "mp-bad"}>{result.row.srp ?? "—"}</td>
                  <td className={`mono hide-sm ${result.validation.item_name_match ? "" : "mp-bad"}`}>
                    {result.row.item_name ?? "—"}
                  </td>
                  <td className={result.validation.size_match ? "" : "mp-bad"}>{result.row.size ?? "—"}</td>
                  <td className={result.validation.color_match ? "" : "mp-bad"}>{result.row.color ?? "—"}</td>
                  <td className={`mono ${result.validation.brand_code_matched ? "" : "mp-bad"}`}>
                    {result.row.brd_code ?? "—"}
                  </td>
                  <td className={`mono hide-sm ${result.validation.sup_code_match ? "" : "mp-bad"}`}>
                    {result.row.sup_code ?? "—"}
                  </td>
                  <td>
                    <span className={`badge ${result.validation.all_checks_passed ? "passed" : "failed"}`}>
                      <span className="dot" />
                      {result.validation.all_checks_passed ? "passed" : "failed"}
                    </span>
                  </td>
                  {/* AI second opinion on *why* a failed row failed (see
                      ai_review.py) — blank for a passed row, always. */}
                  <td className="reasoning-cell">{result.validation.reasoning}</td>
                </tr>
              </tbody>
            </table>
          </div>

          {result.validation.issues.length > 0 && (
            <div className="warn mp-issues">
              {result.validation.issues.map((issue, i) => (
                <div key={i}>{issue}</div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
