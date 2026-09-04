"""FastAPI application entry point.

Endpoints
---------
POST /api/extract-pages Upload a multi-page hangtag PDF (one page per color
                        variant, text-layer tag families) -> scan every page
                        into a COLOR/DEP_DESC/SRP/ITEM NAME/BRD_CODE/SUP_CODE
                        row, check each against the POS masterlist, store.
GET  /api/page-extractions  List everything stored by /api/extract-pages.
GET  /api/masterlist    POS masterlist status (brand-code prefixes loaded).
POST /api/masterlist/reload  Re-scan the POS masterlist CSV and the
                        quarter/month/year date-code reference CSVs.
GET  /api/health       Liveness probe.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .barcode_validation import MasterlistStore
from .config import settings
from .date_code import DateCodeStore
from .page_extraction import extract_pages
from .page_storage import PageRowRepository
from .page_validation import validate_page_row
from .schemas import MultiPageExtractionResponse, PageExtractionRow

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("hangtag")

app = FastAPI(title="Hangtag SKU Extractor", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dependencies.
date_codes = DateCodeStore(settings.reference_dir)
masterlist = MasterlistStore(
    settings.pos_masterlist_csv,
    settings.brd_code_columns,
    settings.brand_code_segment_count,
    settings.sku_segment_separator,
)
page_repository = PageRowRepository(settings.page_extractions_csv)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "masterlist_brand_codes": masterlist.loaded_count(),
        "date_code_reference_loaded": date_codes.loaded(),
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

    rows: list[PageExtractionRow] = []
    for page_row in page_rows:
        validation = validate_page_row(page_row, masterlist, filename_code)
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


@app.get("/api/masterlist")
def masterlist_status() -> dict:
    return {"source": settings.pos_masterlist_csv.name, "brand_codes_loaded": masterlist.loaded_count()}


@app.post("/api/masterlist/reload")
def reload_masterlist() -> dict:
    masterlist.reload()
    date_codes.reload()  # same reference_dir holds the quarter/month/year CSVs
    return {
        "source": settings.pos_masterlist_csv.name,
        "brand_codes_loaded": masterlist.loaded_count(),
        "date_code_reference_loaded": date_codes.loaded(),
    }
