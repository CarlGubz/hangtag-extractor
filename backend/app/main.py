"""FastAPI application entry point.

Endpoints
---------
POST /api/extract-pages Upload a multi-page hangtag PDF (one page per color
                        variant, text-layer tag families) -> scan every page
                        into a COLOR/DEP_DESC/SRP/ITEM NAME/BRD_CODE/SUP_CODE
                        row, check each against the POS masterlist, store.
GET  /api/page-extractions  List everything stored by /api/extract-pages.
POST /api/extract-apparel-pages  Same as /api/extract-pages, for apparel tags
                        (one page per size/color variant) -> a
                        DEP_DESC/SRP/ITEM NAME/SIZE/COLOR/BRD_CODE/SUP_CODE
                        row per page, SIZE also checked via the SIZE
                        reference CSV.
GET  /api/apparel-page-extractions  List everything stored by
                        /api/extract-apparel-pages.
POST /api/scan-apparel-barcode  Live single-tag check, no PDF: a barcode
                        decoded by the browser's camera + the rest of the
                        tag's text typed/pasted -> one row, checked against
                        the POS masterlist the same way, stored in its own
                        history (kept separate from the apparel PDF scans).
GET  /api/live-apparel-scans  List everything stored by
                        /api/scan-apparel-barcode.
GET  /api/apparel-masterlist-lookup  Look up a scanned barcode in the POS
                        masterlist *alone* (no text needed) -> its known
                        DEP_DESC/SIZE/SRP/ITEM NAME/COLOR, formatted ready to
                        drop into the live-scan text box.
GET  /api/masterlist    POS masterlist status (brand-code prefixes loaded).
POST /api/masterlist/reload  Re-scan the POS masterlist CSV and the
                        quarter/month/year/size reference CSVs.
GET  /api/health       Liveness probe.

Every endpoint above that produces a validated row also runs AI review
(ai_review.py) on whichever rows failed automated validation, filling in
that row's `reasoning` field with a short AI-written diagnosis (blank for a
passed row, and whenever AI review isn't configured).
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .ai_review import review_rows
from .apparel_extraction import extract_apparel_pages
from .apparel_page_storage import ApparelPageRowRepository
from .apparel_validation import drop_size_warning_if_not_applicable, row_field, validate_apparel_page_row
from .barcode_validation import MasterlistStore
from .config import settings
from .date_code import DateCodeStore
from .live_apparel_scan import SOURCE_LABEL as LIVE_SCAN_SOURCE_LABEL
from .live_apparel_scan import lookup_apparel_masterlist, parse_live_apparel_scan, suggested_text_from_match
from .page_extraction import extract_pages
from .page_storage import PageRowRepository
from .page_validation import validate_page_row
from .schemas import (
    ApparelMasterlistLookupResponse,
    ApparelPageExtractionRow,
    LiveApparelScanRequest,
    LiveApparelScanResponse,
    MultiPageApparelExtractionResponse,
    MultiPageExtractionResponse,
    PageExtractionRow,
)
from .size_code import SizeCodeStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("hangtag")

app = FastAPI(title="Hangtag Checker", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dependencies.
date_codes = DateCodeStore(settings.reference_dir)
size_codes = SizeCodeStore(settings.reference_dir)
masterlist = MasterlistStore(
    settings.pos_masterlist_csv,
    settings.brd_code_columns,
    settings.brand_code_segment_count,
    settings.sku_segment_separator,
)
page_repository = PageRowRepository(settings.page_extractions_csv)
apparel_page_repository = ApparelPageRowRepository(settings.apparel_page_extractions_csv)
# Same repository class (it's generic over the CSV path/row shape already),
# pointed at its own file — live scans never mix into the PDF scan history.
live_apparel_scan_repository = ApparelPageRowRepository(settings.live_apparel_scans_csv)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "masterlist_brand_codes": masterlist.loaded_count(),
        "date_code_reference_loaded": date_codes.loaded(),
        "size_code_reference_loaded": size_codes.loaded(),
    }


@app.post("/api/extract-pages", response_model=MultiPageExtractionResponse)
async def extract_pages_endpoint(file: UploadFile = File(...)) -> MultiPageExtractionResponse:
    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf") and file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    try:
        page_rows, pages_total, warnings = extract_pages(pdf_bytes, filename)
    except Exception as exc:  # PDF parsing failure
        logger.exception("Multi-page extraction failed for %s", filename)
        raise HTTPException(status_code=422, detail=f"Could not process the PDF: {exc}") from exc

    filename_code = date_codes.code_from_filename(filename)

    validations = [validate_page_row(page_row, masterlist, filename_code) for page_row in page_rows]
    # AI second opinion (see ai_review.py) on whatever failed above — a
    # no-op, cheap, for every row that already passed.
    validations = await review_rows(list(zip(page_rows, validations)), tag_family="bag")

    rows: list[PageExtractionRow] = []
    for page_row, validation in zip(page_rows, validations):
        page_repository.add(page_row, validation, filename)
        rows.append(PageExtractionRow(row=page_row, validation=validation))

    return MultiPageExtractionResponse(
        source_filename=filename,
        filename_date_code=filename_code,
        pages_total=pages_total,
        pages_scanned=len(rows),
        rows=rows,
        all_rows_passed=bool(rows) and all(r.validation.all_checks_passed for r in rows),
        warnings=warnings,
    )


@app.get("/api/page-extractions")
def list_page_extractions() -> dict:
    items = list(reversed(page_repository.list()))  # newest first
    return {"count": len(items), "records": items}


@app.post("/api/extract-apparel-pages", response_model=MultiPageApparelExtractionResponse)
async def extract_apparel_pages_endpoint(file: UploadFile = File(...)) -> MultiPageApparelExtractionResponse:
    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf") and file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    try:
        page_rows, pages_total, warnings = extract_apparel_pages(pdf_bytes, size_codes, filename)
    except Exception as exc:  # PDF parsing failure
        logger.exception("Multi-page apparel extraction failed for %s", filename)
        raise HTTPException(status_code=422, detail=f"Could not process the PDF: {exc}") from exc

    filename_code = date_codes.code_from_filename(filename)

    validations = [
        validate_apparel_page_row(page_row, masterlist, size_codes, filename_code) for page_row in page_rows
    ]
    # Once the masterlist match shows a BRD_CODE is actually a bag (no SIZE
    # at all — see apparel_validation.py), the extraction-time "no SIZE line
    # found" warning is no longer a real problem; drop it before AI review
    # sees it too, so the diagnosis below isn't distracted by a non-issue.
    page_rows = [
        drop_size_warning_if_not_applicable(page_row, validation.masterlist_match)
        for page_row, validation in zip(page_rows, validations)
    ]
    # AI second opinion (see ai_review.py) on whatever failed above — a
    # no-op, cheap, for every row that already passed.
    validations = await review_rows(list(zip(page_rows, validations)), tag_family="apparel")

    rows: list[ApparelPageExtractionRow] = []
    for page_row, validation in zip(page_rows, validations):
        apparel_page_repository.add(page_row, validation, filename)
        rows.append(ApparelPageExtractionRow(row=page_row, validation=validation))

    return MultiPageApparelExtractionResponse(
        source_filename=filename,
        filename_date_code=filename_code,
        pages_total=pages_total,
        pages_scanned=len(rows),
        rows=rows,
        all_rows_passed=bool(rows) and all(r.validation.all_checks_passed for r in rows),
        warnings=warnings,
    )


@app.get("/api/apparel-page-extractions")
def list_apparel_page_extractions() -> dict:
    items = list(reversed(apparel_page_repository.list()))  # newest first
    return {"count": len(items), "records": items}


@app.post("/api/scan-apparel-barcode", response_model=LiveApparelScanResponse)
async def scan_apparel_barcode_endpoint(payload: LiveApparelScanRequest) -> LiveApparelScanResponse:
    if not (payload.barcode or "").strip() and not (payload.text or "").strip():
        raise HTTPException(status_code=400, detail="Scan a barcode or enter the tag's text first.")

    row = parse_live_apparel_scan(payload.barcode, payload.text, size_codes)
    if row is None:
        raise HTTPException(
            status_code=422,
            detail="Could not find a barcode-shaped line (e.g. "
            "M-1304-KHA-1-040J2600-SWD122-0001398) in the scanned barcode or the pasted text.",
        )

    # No filename here, so there's no filename date code to cross-check —
    # validate_apparel_page_row handles a None filename_date_code by skipping
    # that check rather than failing it (same as apparel PDF pages already do).
    # check_sup_code=False: SUP_CODE isn't checked for this flow specifically
    # — a real camera scan can read fewer barcode segments than the tag's
    # full printed line, leaving it blank through no fault of the tag (see
    # apparel_validation.py); the PDF upload flows still check it for real.
    validation = validate_apparel_page_row(row, masterlist, size_codes, None, check_sup_code=False)
    # Once the masterlist match shows this BRD_CODE is actually a bag (no
    # SIZE at all — see apparel_validation.py), the "no SIZE line found"
    # warning below is no longer a real problem; drop it rather than have
    # it read like one.
    row = drop_size_warning_if_not_applicable(row, validation.masterlist_match)
    # AI second opinion (see ai_review.py) — only actually calls out if this
    # one row failed; a no-op otherwise.
    [validation] = await review_rows([(row, validation)], tag_family="live-scan")
    live_apparel_scan_repository.add(row, validation, LIVE_SCAN_SOURCE_LABEL)
    return LiveApparelScanResponse(row=row, validation=validation, warnings=list(row.warnings))


@app.get("/api/live-apparel-scans")
def list_live_apparel_scans() -> dict:
    items = list(reversed(live_apparel_scan_repository.list()))  # newest first
    return {"count": len(items), "records": items}


@app.get("/api/apparel-masterlist-lookup", response_model=ApparelMasterlistLookupResponse)
def apparel_masterlist_lookup_endpoint(
    barcode: str = Query(..., min_length=1),
) -> ApparelMasterlistLookupResponse:
    match = lookup_apparel_masterlist(barcode, masterlist, size_codes)
    if match is None:
        return ApparelMasterlistLookupResponse(found=False)

    size_sku = (row_field(match.row, *settings.size_columns) or "").strip()
    size_label = size_codes.to_label(size_sku) if size_sku and size_sku != "0" else None

    return ApparelMasterlistLookupResponse(
        found=True,
        dep_desc=row_field(match.row, *settings.department_columns),
        srp=row_field(match.row, *settings.uprice_columns),
        item_name=row_field(match.row, *settings.item_name_columns),
        size=size_label,
        color=row_field(match.row, *settings.color_columns),
        sup_code=row_field(match.row, *settings.sup_code_columns),
        suggested_text=suggested_text_from_match(match, size_codes),
    )


@app.get("/api/masterlist")
def masterlist_status() -> dict:
    return {"source": settings.pos_masterlist_csv.name, "brand_codes_loaded": masterlist.loaded_count()}


@app.post("/api/masterlist/reload")
def reload_masterlist() -> dict:
    masterlist.reload()
    date_codes.reload()  # same reference_dir holds the quarter/month/year/size CSVs
    size_codes.reload()
    return {
        "source": settings.pos_masterlist_csv.name,
        "brand_codes_loaded": masterlist.loaded_count(),
        "date_code_reference_loaded": date_codes.loaded(),
        "size_code_reference_loaded": size_codes.loaded(),
    }
