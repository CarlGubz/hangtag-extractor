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
    # AI second-opinion diagnosis of *why* this row failed (see ai_review.py)
    # — populated only when all_checks_passed is False and AI review is
    # configured; left None otherwise, including for every passed row.
    reasoning: Optional[str] = None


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


class ApparelPageRow(BaseModel):
    """One page of a multi-page apparel hangtag PDF (one size/color variant),
    read from the PDF's text layer. Same shape as :class:`PageRow` plus
    ``size`` — see ``apparel_extraction.py``."""
    page_number: int                          # 1-indexed, PDF page order
    dep_desc: Optional[str] = None            # e.g. "Men's Apparel"
    srp: Optional[str] = None                 # e.g. "1,200"
    item_name: Optional[str] = None           # e.g. "Stuart Shorts"
    size: Optional[str] = None                # e.g. "XS"
    color: Optional[str] = None               # e.g. "Khaki"
    brd_code: Optional[str] = None            # e.g. "M-1304-KHA-1"
    sup_code: Optional[str] = None            # e.g. "SWD122"
    full_line: Optional[str] = None           # the whole barcode line
    sku_segment: Optional[str] = None         # e.g. "040J2600"
    method: str = "none"                      # "text-layer" | "ocr" | "none"
    warnings: List[str] = Field(default_factory=list)


class ApparelPageValidationResult(BaseModel):
    """Result of checking one ApparelPageRow against the POS masterlist
    (located via BRD_CODE), the SIZE reference CSV, and the filename's date
    code."""
    brand_code_matched: bool = False
    masterlist_match: Optional[MasterlistMatch] = None

    color_match: bool = False
    dep_desc_match: bool = False
    srp_match: bool = False
    item_name_match: bool = False
    size_match: bool = False
    sup_code_match: bool = False

    # Q4_Dec_2026 -> 040L2600 (see date_code.py), checked against this page's
    # SKU segment.
    filename_date_code: Optional[str] = None
    filename_date_code_match: bool = False

    all_checks_passed: bool = False
    issues: List[str] = Field(default_factory=list)
    # AI second-opinion diagnosis of *why* this row failed (see ai_review.py)
    # — populated only when all_checks_passed is False and AI review is
    # configured; left None otherwise, including for every passed row.
    reasoning: Optional[str] = None


class ApparelPageExtractionRow(BaseModel):
    row: ApparelPageRow
    validation: ApparelPageValidationResult


class MultiPageApparelExtractionResponse(BaseModel):
    source_filename: str
    filename_date_code: Optional[str] = None  # e.g. "040L2600", derived from the filename
    pages_total: int                          # total pages in the PDF
    pages_scanned: int                        # pages a data row was extracted from
    rows: List[ApparelPageExtractionRow] = Field(default_factory=list)
    all_rows_passed: bool = False
    warnings: List[str] = Field(default_factory=list)  # e.g. pages skipped, no text layer


class LiveApparelScanRequest(BaseModel):
    """One physical hangtag checked live, no PDF: ``barcode`` is the value
    the browser's camera decoded off the tag's barcode (optional — it can
    also be typed straight into ``text`` instead), ``text`` is the rest of
    the tag's printed lines (DEP_DESC / SRP / ITEM NAME / SIZE / COLOR),
    typed or pasted by whoever is holding the tag."""
    barcode: Optional[str] = None
    text: str = ""


class LiveApparelScanResponse(BaseModel):
    row: ApparelPageRow
    validation: ApparelPageValidationResult
    warnings: List[str] = Field(default_factory=list)


class ApparelMasterlistLookupResponse(BaseModel):
    """What the POS masterlist has on file for a scanned barcode alone —
    used to pre-fill the live-scan text box (see
    ``live_apparel_scan.lookup_apparel_masterlist`` /
    ``suggested_text_from_match``)."""
    found: bool
    dep_desc: Optional[str] = None
    srp: Optional[str] = None
    item_name: Optional[str] = None
    size: Optional[str] = None          # the label (e.g. "XS"), not the SKU code
    color: Optional[str] = None
    sup_code: Optional[str] = None
    suggested_text: Optional[str] = None  # ready to drop straight into the text box
