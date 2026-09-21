"""Application configuration.

All tunables live here so behaviour can be changed with environment variables
(prefixed with ``HT_``) without touching code — e.g. ``HT_DPI=400``.
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # .../backend

# `Settings.model_config`'s own `env_file` support (below) only feeds values
# from .env into *this class's* HT_-prefixed fields — it never touches the
# real process environment. That's exactly why ANTHROPIC_API_KEY (read
# directly by the `anthropic` SDK via `os.environ`, not an HT_ setting —
# see ai_review.py) sitting in backend/.env was invisible to it: nothing
# ever exported it there. `load_dotenv()` does that export, for
# ANTHROPIC_API_KEY and anything else non-HT_-prefixed a .env file might
# carry, without changing how the HT_ settings below are read (pydantic-
# settings still reads those the same way either way — this just also
# populates os.environ as a side effect). `override=False` leaves a
# variable the shell/host already set alone, matching normal .env semantics.
load_dotenv(BASE_DIR / ".env", override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HT_", env_file=".env", extra="ignore")

    # --- Storage -------------------------------------------------------------
    data_dir: Path = BASE_DIR / "data"
    # Holds the quarter/month/year date-code lookup CSVs (see date_code.py).
    reference_dir: Path = BASE_DIR / "data" / "reference"

    dpi: int = 300  # PDF -> raster render resolution (multi-page OCR fallback)

    # The SKU is one segment of the full barcode line, e.g. for
    # "U-1205-AGN-0-040L2600-SWD026-0001364" the SKU is segment 5 ("040L2600").
    # 1-indexed; change the separator too if the tag family isn't hyphen-joined.
    sku_segment_index: int = 5
    sku_segment_separator: str = "-"

    # --- POS masterlist lookup -----------------------------------------------
    # BRD_CODE (leading segments 1..N of the barcode line, e.g. "U-1205-AGN")
    # locates a row in the POS masterlist CSV — see page_validation.py.
    # A plain string (not Path) so this can also hold an http(s):// URL — a
    # Path would silently collapse "https://" down to "https:/" — e.g. a
    # Google Sheet's "Publish to web" CSV export link, re-fetched on every
    # MasterlistStore.reload() (see barcode_validation.py).
    pos_masterlist_csv: str = str(BASE_DIR / "data" / "pos-masterlist-data-tracker.csv")
    brd_code_columns: List[str] = ["BRD_CODE", "BRD CODE", "brand_code"]
    brand_code_segment_count: int = 3
    date_code_segment_index: int = 6

    # Column names accepted for each looked-up field (first hit wins).
    uprice_columns: List[str] = ["UPRICE", "PRICE", "U PRICE"]
    department_columns: List[str] = ["DEP_DESC", "DEPARTMENT", "DEPT_DESC"]
    color_columns: List[str] = ["COLOR"]
    item_name_columns: List[str] = ["ITEM NAME", "ITEM_NAME", "ITEMNAME"]
    sup_code_columns: List[str] = ["SUP_CODE", "SUPPLIER_CODE", "SUP CODE"]
    # Apparel-only: masterlist column holding the SIZE-SKU code (see
    # size_code.py / reference/SWD-Hangtag-Format-SIZE.csv).
    size_columns: List[str] = ["SIZE"]

    # --- Multi-page hangtag scan (text-layer tag families) -----------------
    # Some tag families print DEP_DESC / SRP / ITEM NAME / the barcode line /
    # SUP_CODE as real PDF text on every page (one page per color variant),
    # e.g. the "boundless basics" family. `page_extraction.py` scans every
    # page of the upload, anchors on the barcode line (same segment logic as
    # above: BRD_CODE = leading segments before the SKU segment, SUP_CODE =
    # segment `date_code_segment_index`), and reads item name / color /
    # department relative to that line's position, since that's how they're
    # laid out on this tag family. Adjust the offsets below if a different
    # family lays its lines out differently.
    page_item_name_line_offset: int = -2   # lines before the barcode line
    page_color_line_offset: int = -1       # lines before the barcode line
    page_dep_desc_line_offset: int = 1     # lines after the barcode line
    page_extractions_csv: Path = BASE_DIR / "data" / "page_extractions.csv"

    # A page with no text layer at all (a genuinely scanned/rasterized tag)
    # falls back to Tesseract OCR of the whole page. --psm 6 ("a single
    # uniform block of text") is a reasonable default for stacked tag lines;
    # try 4 ("single column of variable sizes") if that layout fits better.
    page_ocr_psm: int = 6

    # --- Multi-page apparel hangtag scan ------------------------------------
    # Same idea as the bag flow above, plus a SIZE field (see
    # size_code.py / apparel_extraction.py). SIZE isn't read via a fixed line
    # offset — bag tags have already shown that isn't reliable across
    # layouts — instead a line is recognized as SIZE by matching it against
    # the known labels in the SIZE reference CSV.
    apparel_page_extractions_csv: Path = BASE_DIR / "data" / "apparel_page_extractions.csv"

    # --- Live apparel barcode check (camera scan + pasted text, no PDF) -----
    # Same row shape as the apparel PDF flow above (see live_apparel_scan.py),
    # but its own CSV/history — kept separate so a live counter check never
    # mixes into the PDF-upload scan history, same as bags vs. apparel above.
    live_apparel_scans_csv: Path = BASE_DIR / "data" / "live_apparel_scans.csv"

    # --- Web ---------------------------------------------------------------
    cors_origins: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # --- AI second-opinion review (ai_review.py) ------------------------------
    # Every row that fails automated masterlist validation (any tag family,
    # any capture method) gets a short plain-English diagnosis from Claude —
    # shown as that row's "Reasoning" column — on top of the deterministic
    # pass/fail check, which stays authoritative either way. Off entirely, or
    # with no Anthropic credentials configured (ANTHROPIC_API_KEY — read
    # directly by the `anthropic` SDK, not an HT_ setting), the Reasoning
    # column just stays blank; nothing else about the app depends on it.
    ai_review_enabled: bool = True
    ai_model: str = "claude-opus-5"
    # How many failed rows in one batch (one PDF upload) get reviewed
    # concurrently — caps how hard one upload can hit the Anthropic API.
    ai_review_max_concurrency: int = 4


settings = Settings()
