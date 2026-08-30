"""FastAPI application entry point.

Endpoints
---------
POST /api/extract      Upload a hangtag PDF -> extract SKU, compare, validate, store.
GET  /api/records      List everything stored so far.
GET  /api/references   List reference data sources currently loaded.
POST /api/references/reload  Re-scan the reference directory.
GET  /api/masterlist    POS masterlist status (brand-code prefixes loaded).
POST /api/masterlist/reload  Re-scan the POS masterlist CSV.
GET  /api/health       Liveness probe.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .barcode_validation import MasterlistStore, validate_barcode
from .comparison import ReferenceStore
from .config import settings
from .ocr import extract_sku
from .schemas import (
    RecordsResponse,
    ReferencesResponse,
    SkuRecord,
    UploadResponse,
)
from .storage import CsvSkuRepository

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("hangtag")

app = FastAPI(title="Hangtag SKU Extractor", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dependencies (swap CsvSkuRepository for a Postgres one later — same interface).
repository = CsvSkuRepository(settings.extracted_csv)
references = ReferenceStore(settings.reference_dir, settings.reference_sku_columns)
masterlist = MasterlistStore(
    settings.pos_masterlist_csv,
    settings.brd_code_columns,
    settings.brand_code_segment_count,
    settings.sku_segment_separator,
    uprice_columns=settings.uprice_columns,
    department_columns=settings.department_columns,
    color_columns=settings.color_columns,
    item_name_columns=settings.item_name_columns,
)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "reference_sources": references.sources(),
        "masterlist_brand_codes": masterlist.loaded_count(),
    }


@app.post("/api/extract", response_model=UploadResponse)
async def extract(file: UploadFile = File(...)) -> UploadResponse:
    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf") and file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    try:
        extraction = extract_sku(pdf_bytes)
    except Exception as exc:  # rendering / OCR failure
        logger.exception("Extraction failed for %s", filename)
        raise HTTPException(status_code=422, detail=f"Could not process the PDF: {exc}") from exc

    comparison = references.compare(extraction.sku)
    validation = validate_barcode(
        extraction.full_line,
        filename,
        masterlist,
        sku_segment_index=settings.sku_segment_index,
        date_code_segment_index=settings.date_code_segment_index,
        brand_code_segment_count=settings.brand_code_segment_count,
        separator=settings.sku_segment_separator,
    )

    # "Reference data" now spans two things: any CSVs dropped in
    # backend/data/reference/ (comparison.matched, empty by default) *and*
    # the POS masterlist. The masterlist only counts as a match if *every*
    # barcode check passes (brand code, price/department/color/item name
    # populated, SKU + date code in the filename) — finding the brand code
    # alone isn't enough to call it "in reference data".
    matched_sources = {m.source for m in comparison.matches}
    if validation.all_checks_passed:
        matched_sources.add(masterlist.csv_path.name)
    comparison.sources_checked = sorted(set(comparison.sources_checked) | {masterlist.csv_path.name})

    if not extraction.sku:
        match_status = "no_sku"
    elif comparison.matched or validation.all_checks_passed:
        match_status = "matched"
    else:
        match_status = "unmatched"

    if not extraction.full_line:
        validation_status = "not_checked"
    elif validation.all_checks_passed:
        validation_status = "passed"
    else:
        validation_status = "failed"

    record = repository.add(
        SkuRecord(
            sku=extraction.sku,
            full_line=extraction.full_line,
            source_filename=filename,
            method=extraction.method,
            confidence=extraction.confidence,
            match_status=match_status,
            matched_sources=sorted(matched_sources),
            brand_code=validation.brand_code,
            validation_status=validation_status,
            validation_issues=validation.issues,
        )
    )

    return UploadResponse(extraction=extraction, comparison=comparison, validation=validation, record=record)


@app.get("/api/records", response_model=RecordsResponse)
def records() -> RecordsResponse:
    items = list(reversed(repository.list()))  # newest first
    return RecordsResponse(count=len(items), records=items)


@app.get("/api/references", response_model=ReferencesResponse)
def list_references() -> ReferencesResponse:
    sources = references.sources()
    return ReferencesResponse(count=len(sources), sources=sources)


@app.post("/api/references/reload", response_model=ReferencesResponse)
def reload_references() -> ReferencesResponse:
    references.reload()
    sources = references.sources()
    return ReferencesResponse(count=len(sources), sources=sources)


@app.get("/api/masterlist")
def masterlist_status() -> dict:
    return {"source": settings.pos_masterlist_csv.name, "brand_codes_loaded": masterlist.loaded_count()}


@app.post("/api/masterlist/reload")
def reload_masterlist() -> dict:
    masterlist.reload()
    return {"source": settings.pos_masterlist_csv.name, "brand_codes_loaded": masterlist.loaded_count()}
