"""Application configuration.

All tunables live here so behaviour can be changed with environment variables
(prefixed with ``HT_``) without touching code — e.g. ``HT_DPI=400``.
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # .../backend


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HT_", env_file=".env", extra="ignore")

    # --- Storage -----------------------------------------------------------
    data_dir: Path = BASE_DIR / "data"
    extracted_csv: Path = BASE_DIR / "data" / "extracted_skus.csv"
    reference_dir: Path = BASE_DIR / "data" / "reference"

    # Column names we accept as "the SKU column" in reference CSVs (first hit wins).
    reference_sku_columns: List[str] = ["sku", "SKU", "style_code", "code", "product_code"]

    # --- OCR / rendering ---------------------------------------------------
    dpi: int = 300                       # PDF -> raster render resolution
    ocr_upscale: float = 2.0             # upscale the green crop before OCR
    ocr_psm: int = 8                     # Tesseract page-seg mode for the green crop (8 = single word)
    ocr_whitelist: str = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

    # Fraction of the page height (from the bottom) searched for the code
    # line's ink band, so its crop excludes the barcode bars above it (a
    # fixed-percentage crop risks sweeping bar tips in with the text, which
    # garbles the leading characters, e.g. "U-1205-AGN" read as "4205-AGN").
    text_line_search_frac: float = 0.5
    full_line_upscale: float = 3.0       # upscale the isolated text-line crop before OCR

    # Green-highlight detection (HSV, OpenCV ranges: H 0-179, S/V 0-255).
    # Defaults capture a bright lime/green highlight while ignoring the gold border.
    green_hsv_lower: List[int] = [35, 60, 60]
    green_hsv_upper: List[int] = [90, 255, 255]
    min_green_area_px: int = 400         # ignore green specks smaller than this

    # If True, try the PDF text layer inside the green box first (exact glyphs,
    # no OCR error). Falls back to raster OCR automatically. Default False so the
    # behaviour matches a pure-OCR pipeline out of the box.
    prefer_text_layer: bool = False

    # Optional strict format check for the extracted SKU (Python regex, or "").
    # Example for the sample tag family: r"[0-9A-Z]{6,10}"
    sku_regex: str = ""

    # The SKU is one segment of the full barcode line, e.g. for
    # "U-1205-AGN-0-040L2600-SWD026-0001364" the SKU is segment 5 ("040L2600").
    # 1-indexed; change the separator too if the tag family isn't hyphen-joined.
    sku_segment_index: int = 5
    sku_segment_separator: str = "-"

    # --- Barcode business-rule validation -----------------------------------
    # The full barcode line is checked against business rules, e.g. for
    # "U-1205-AGN-0-040L2600-SWD026-0001364":
    #
    #   1. Brand code (leading segments 1..N, "U-1205-AGN") must appear in the
    #      BRD_CODE column of the POS masterlist CSV. This also locates the
    #      masterlist row used for checks 2-5 below.
    #   2-5. That same row's UPRICE / DEP_DESC / COLOR / ITEM NAME must be
    #      populated (e.g. "P850" / "Unisex" / "Army Green" / "DVL Chibi") —
    #      surfaced as reference info and flagged if missing.
    #   6. The SKU segment (segment `sku_segment_index`, "040L2600") must
    #      appear in the uploaded file's *filename*.
    #   7. The date-code segment (segment `date_code_segment_index`,
    #      "SWD026") must appear in the uploaded file's *filename*.
    #
    # (The trailing serial-number segment, e.g. "0001364", isn't checked
    # against anything — it's disregarded.)
    pos_masterlist_csv: Path = BASE_DIR / "data" / "pos-masterlist-data-tracker.csv"
    brd_code_columns: List[str] = ["BRD_CODE", "BRD CODE", "brand_code"]
    brand_code_segment_count: int = 3
    date_code_segment_index: int = 6

    # Column names accepted for each looked-up field (first hit wins).
    uprice_columns: List[str] = ["UPRICE", "PRICE", "U PRICE"]
    department_columns: List[str] = ["DEP_DESC", "DEPARTMENT", "DEPT_DESC"]
    color_columns: List[str] = ["COLOR"]
    item_name_columns: List[str] = ["ITEM NAME", "ITEM_NAME", "ITEMNAME"]

    # --- Web ---------------------------------------------------------------
    cors_origins: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def green_hsv_lower_arr(self):
        import numpy as np
        return np.array(self.green_hsv_lower, dtype="uint8")

    @property
    def green_hsv_upper_arr(self):
        import numpy as np
        return np.array(self.green_hsv_upper, dtype="uint8")


settings = Settings()
