"""Pydantic models for the multi-page hangtag scan API."""
from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class MasterlistMatch(BaseModel):
    source: str                               # POS masterlist CSV file name
    brd_code: str                             # the full BRD_CODE value matched, e.g. "U-1205-AGN-0"
    row: Dict[str, str]                       # the full matched row


class PageRow(BaseModel):
    """One page of a multi-page hangtag PDF (one color variant), read from
    the PDF's text layer."""
    page_number: int                          # 1-indexed, PDF page order
    dep_desc: Optional[str] = None            # e.g. "Unisex"
    srp: Optional[str] = None                 # e.g. "1,200"
    item_name: Optional[str] = None           # e.g. "DVL Mini Clutch Sling"
    color: Optional[str] = None               # e.g. "Black"
    brd_code: Optional[str] = None            # e.g. "U-443-BLK-0"
    sup_code: Optional[str] = None            # e.g. "SWD031"
    full_line: Optional[str] = None           # the whole barcode line
    sku_segment: Optional[str] = None         # e.g. "040L2600"
    method: str = "none"                      # "text-layer" | "ocr" | "none"
    warnings: List[str] = Field(default_factory=list)


class PageValidationResult(BaseModel):
    """Result of checking one PageRow against the POS masterlist (located via
    BRD_CODE) and the filename's date code."""
    brand_code_matched: bool = False
    masterlist_match: Optional[MasterlistMatch] = None

    color_match: bool = False
    dep_desc_match: bool = False
    srp_match: bool = False
    item_name_match: bool = False
    sup_code_match: bool = False

    # Q4_Dec_2026 -> 040L2600 (see date_code.py), checked against this page's
    # SKU segment.
    filename_date_code: Optional[str] = None
    filename_date_code_match: bool = False

    all_checks_passed: bool = False
    issues: List[str] = Field(default_factory=list)


class PageExtractionRow(BaseModel):
    row: PageRow
    validation: PageValidationResult


class MultiPageExtractionResponse(BaseModel):
    source_filename: str
    filename_date_code: Optional[str] = None  # e.g. "040L2600", derived from the filename
    pages_total: int                          # total pages in the PDF
    pages_scanned: int                        # pages a data row was extracted from
    rows: List[PageExtractionRow] = Field(default_factory=list)
    all_rows_passed: bool = False
    warnings: List[str] = Field(default_factory=list)  # e.g. pages skipped, no text layer
