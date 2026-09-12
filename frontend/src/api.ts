import type {
  ApparelMasterlistLookupResponse,
  ApparelPageExtractionsResponse,
  LiveApparelScanRequest,
  LiveApparelScanResponse,
  LiveApparelScansResponse,
  MultiPageApparelExtractionResponse,
  MultiPageExtractionResponse,
  PageExtractionsResponse,
} from "./types";

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function extractPages(file: File): Promise<MultiPageExtractionResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/extract-pages", { method: "POST", body: form });
  return handle<MultiPageExtractionResponse>(res);
}

export async function fetchPageExtractions(): Promise<PageExtractionsResponse> {
  const res = await fetch("/api/page-extractions");
  return handle<PageExtractionsResponse>(res);
}

export async function extractApparelPages(file: File): Promise<MultiPageApparelExtractionResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/extract-apparel-pages", { method: "POST", body: form });
  return handle<MultiPageApparelExtractionResponse>(res);
}

export async function fetchApparelPageExtractions(): Promise<ApparelPageExtractionsResponse> {
  const res = await fetch("/api/apparel-page-extractions");
  return handle<ApparelPageExtractionsResponse>(res);
}

export async function scanApparelBarcode(payload: LiveApparelScanRequest): Promise<LiveApparelScanResponse> {
  const res = await fetch("/api/scan-apparel-barcode", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handle<LiveApparelScanResponse>(res);
}

export async function fetchLiveApparelScans(): Promise<LiveApparelScansResponse> {
  const res = await fetch("/api/live-apparel-scans");
  return handle<LiveApparelScansResponse>(res);
}

export async function lookupApparelMasterlist(barcode: string): Promise<ApparelMasterlistLookupResponse> {
  const res = await fetch(`/api/apparel-masterlist-lookup?barcode=${encodeURIComponent(barcode)}`);
  return handle<ApparelMasterlistLookupResponse>(res);
}
