export interface MasterlistMatch {
  source: string;
  brd_code: string;
  row: Record<string, string>;
}

export interface PageRow {
  page_number: number;
  dep_desc: string | null;
  srp: string | null;
  item_name: string | null;
  color: string | null;
  brd_code: string | null;
  sup_code: string | null;
  full_line: string | null;
  sku_segment: string | null;
  method: string;
  warnings: string[];
}

export interface PageValidationResult {
  brand_code_matched: boolean;
  masterlist_match: MasterlistMatch | null;
  color_match: boolean;
  dep_desc_match: boolean;
  srp_match: boolean;
  item_name_match: boolean;
  sup_code_match: boolean;
  filename_date_code: string | null;
  filename_date_code_match: boolean;
  all_checks_passed: boolean;
  issues: string[];
  // AI second-opinion diagnosis of why this row failed — null for a passed
  // row, or whenever AI review isn't configured. See ai_review.py.
  reasoning: string | null;
}

// Raw rows as returned by GET /api/page-extractions (read straight from the
// CSV — every value is a string).
export interface PageExtractionCsvRow {
  COLOR: string;
  DEP_DESC: string;
  SRP: string;
  "ITEM NAME": string;
  BRD_CODE: string;
  SUP_CODE: string;
  id: string;
  source_filename: string;
  page_number: string;
  full_line: string;
  sku_segment: string;
  brand_code_matched: string;
  color_match: string;
  dep_desc_match: string;
  srp_match: string;
  item_name_match: string;
  sup_code_match: string;
  filename_date_code: string;
  filename_date_code_match: string;
  all_checks_passed: string;
  issues: string;
  reasoning: string;
  extracted_at: string;
}

export interface PageExtractionsResponse {
  count: number;
  records: PageExtractionCsvRow[];
}

export interface PageExtractionRow {
  row: PageRow;
  validation: PageValidationResult;
}

export interface MultiPageExtractionResponse {
  source_filename: string;
  filename_date_code: string | null;
  pages_total: number;
  pages_scanned: number;
  rows: PageExtractionRow[];
  all_rows_passed: boolean;
  warnings: string[];
}

// ---- Apparel hangtag scan (adds SIZE) -------------------------------------

export interface ApparelPageRow {
  page_number: number;
  dep_desc: string | null;
  srp: string | null;
  item_name: string | null;
  size: string | null;
  color: string | null;
  brd_code: string | null;
  sup_code: string | null;
  full_line: string | null;
  sku_segment: string | null;
  method: string;
  warnings: string[];
}

export interface ApparelPageValidationResult {
  brand_code_matched: boolean;
  masterlist_match: MasterlistMatch | null;
  color_match: boolean;
  dep_desc_match: boolean;
  srp_match: boolean;
  item_name_match: boolean;
  size_match: boolean;
  sup_code_match: boolean;
  filename_date_code: string | null;
  filename_date_code_match: boolean;
  all_checks_passed: boolean;
  issues: string[];
  // AI second-opinion diagnosis of why this row failed — null for a passed
  // row, or whenever AI review isn't configured. See ai_review.py.
  reasoning: string | null;
}

// Raw rows as returned by GET /api/apparel-page-extractions.
export interface ApparelPageExtractionCsvRow {
  DEP_DESC: string;
  SRP: string;
  "ITEM NAME": string;
  SIZE: string;
  COLOR: string;
  BRD_CODE: string;
  SUP_CODE: string;
  id: string;
  source_filename: string;
  page_number: string;
  full_line: string;
  sku_segment: string;
  brand_code_matched: string;
  color_match: string;
  dep_desc_match: string;
  srp_match: string;
  item_name_match: string;
  size_match: string;
  sup_code_match: string;
  filename_date_code: string;
  filename_date_code_match: string;
  all_checks_passed: string;
  issues: string;
  reasoning: string;
  extracted_at: string;
}

export interface ApparelPageExtractionsResponse {
  count: number;
  records: ApparelPageExtractionCsvRow[];
}

export interface ApparelPageExtractionRow {
  row: ApparelPageRow;
  validation: ApparelPageValidationResult;
}

export interface MultiPageApparelExtractionResponse {
  source_filename: string;
  filename_date_code: string | null;
  pages_total: number;
  pages_scanned: number;
  rows: ApparelPageExtractionRow[];
  all_rows_passed: boolean;
  warnings: string[];
}

// ---- Live apparel barcode check (camera scanner + pasted tag text) -------

export interface LiveApparelScanRequest {
  barcode: string | null;
  text: string;
}

export interface LiveApparelScanResponse {
  row: ApparelPageRow;
  validation: ApparelPageValidationResult;
  warnings: string[];
}

// GET /api/apparel-masterlist-lookup — what the POS masterlist has on file
// for a scanned barcode alone, used to auto-fill the text box below it.
export interface ApparelMasterlistLookupResponse {
  found: boolean;
  dep_desc: string | null;
  srp: string | null;
  item_name: string | null;
  size: string | null;
  color: string | null;
  sup_code: string | null;
  suggested_text: string | null;
}

// GET /api/live-apparel-scans — same CSV row shape as the apparel PDF flow
// (live_apparel_scan_repository is the same ApparelPageRowRepository class,
// just pointed at its own file), so it reuses ApparelPageExtractionCsvRow.
export interface LiveApparelScansResponse {
  count: number;
  records: ApparelPageExtractionCsvRow[];
}
