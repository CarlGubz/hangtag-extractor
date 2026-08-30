"""Pydantic models shared by the API, OCR, storage and comparison layers."""
from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class ExtractionResult(BaseModel):
    """Output of the OCR / text-layer pipeline for one PDF."""
    sku: Optional[str] = None                 # the green-highlighted segment, e.g. "040L2600"
    full_line: Optional[str] = None           # whole code under the barcode
    method: str = "none"                      # "text-layer" | "ocr" | "none"
    confidence: Optional[float] = None        # mean OCR confidence 0-100 (100 for text-layer)
    green_found: bool = False
    crop_png_b64: Optional[str] = None        # data-URI PNG of the green crop (UI verification)
    raw_ocr: Optional[str] = None             # unfiltered OCR output, for debugging
    warnings: List[str] = Field(default_factory=list)


class ReferenceMatch(BaseModel):
    source: str                               # reference CSV file name
    sku: str
    row: Dict[str, str]                       # the full matched row


class ComparisonResult(BaseModel):
    sku: Optional[str] = None
    matched: bool = False
    matches: List[ReferenceMatch] = Field(default_factory=list)
    sources_checked: List[str] = Field(default_factory=list)


class MasterlistMatch(BaseModel):
    source: str                               # POS masterlist CSV file name
    brd_code: str                             # the full BRD_CODE value matched, e.g. "U-1205-AGN-0"
    row: Dict[str, str]                       # the full matched row


class BarcodeValidationResult(BaseModel):
    """Result of checking the barcode line against business rules: brand code
    (and the masterlist row it locates) in the POS masterlist, and SKU /
    date-code segments in the uploaded filename."""
    brand_code: Optional[str] = None          # e.g. "U-1205-AGN"
    brand_code_matched: bool = False
    brand_code_matches: List[MasterlistMatch] = Field(default_factory=list)

    # Surfaced from the masterlist row the brand code matched.
    price: Optional[str] = None               # e.g. "P850" (from UPRICE)
    price_found: bool = False
    department: Optional[str] = None          # e.g. "Unisex" (from DEP_DESC)
    department_found: bool = False
    color: Optional[str] = None               # e.g. "Army Green" (from COLOR)
    color_found: bool = False
    item_name: Optional[str] = None           # e.g. "DVL Chibi" (from ITEM NAME)
    item_name_found: bool = False

    sku_segment: Optional[str] = None         # e.g. "040L2600"
    sku_in_filename: bool = False
    date_code: Optional[str] = None           # e.g. "SWD026"
    date_code_in_filename: bool = False

    all_checks_passed: bool = False
    issues: List[str] = Field(default_factory=list)


class SkuRecord(BaseModel):
    """A stored extraction (one row in extracted_skus.csv)."""
    id: Optional[str] = None
    sku: Optional[str] = None
    full_line: Optional[str] = None
    source_filename: Optional[str] = None
    method: str = "none"
    confidence: Optional[float] = None
    match_status: str = "unmatched"           # "matched" | "unmatched" | "no_sku"
    matched_sources: List[str] = Field(default_factory=list)
    brand_code: Optional[str] = None          # e.g. "U-1205-AGN"
    validation_status: str = "not_checked"    # "passed" | "failed" | "not_checked"
    validation_issues: List[str] = Field(default_factory=list)
    extracted_at: Optional[str] = None        # ISO-8601 UTC


class UploadResponse(BaseModel):
    extraction: ExtractionResult
    comparison: ComparisonResult
    validation: BarcodeValidationResult
    record: SkuRecord


class RecordsResponse(BaseModel):
    count: int
    records: List[SkuRecord]


class ReferencesResponse(BaseModel):
    count: int
    sources: List[str]
