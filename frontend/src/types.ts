export interface ExtractionResult {
  sku: string | null;
  full_line: string | null;
  method: string;
  confidence: number | null;
  green_found: boolean;
  crop_png_b64: string | null;
  raw_ocr: string | null;
  warnings: string[];
}

export interface ReferenceMatch {
  source: string;
  sku: string;
  row: Record<string, string>;
}

export interface ComparisonResult {
  sku: string | null;
  matched: boolean;
  matches: ReferenceMatch[];
  sources_checked: string[];
}

export interface MasterlistMatch {
  source: string;
  brd_code: string;
  row: Record<string, string>;
}

export interface BarcodeValidationResult {
  brand_code: string | null;
  brand_code_matched: boolean;
  brand_code_matches: MasterlistMatch[];

  price: string | null;
  price_found: boolean;
  department: string | null;
  department_found: boolean;
  color: string | null;
  color_found: boolean;
  item_name: string | null;
  item_name_found: boolean;

  sku_segment: string | null;
  sku_in_filename: boolean;
  date_code: string | null;
  date_code_in_filename: boolean;

  all_checks_passed: boolean;
  issues: string[];
}

export interface SkuRecord {
  id: string | null;
  sku: string | null;
  full_line: string | null;
  source_filename: string | null;
  method: string;
  confidence: number | null;
  match_status: "matched" | "unmatched" | "no_sku";
  matched_sources: string[];
  brand_code: string | null;
  validation_status: "passed" | "failed" | "not_checked";
  validation_issues: string[];
  extracted_at: string | null;
}

export interface UploadResponse {
  extraction: ExtractionResult;
  comparison: ComparisonResult;
  validation: BarcodeValidationResult;
  record: SkuRecord;
}

export interface RecordsResponse {
  count: number;
  records: SkuRecord[];
}
