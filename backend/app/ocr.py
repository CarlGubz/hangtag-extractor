"""Extract the SKU from a hangtag PDF's barcode line.

The full barcode line (e.g. ``U-1205-AGN-0-040L2600-SWD026-0001364``) is read
first, then the SKU is taken as one specific segment of it — segment
``settings.sku_segment_index`` (1-indexed, default 5 -> ``"040L2600"``) when
split on ``settings.sku_segment_separator`` (default ``"-"``).

Two strategies for reading the line, in order of accuracy:

1. **Text layer** (optional, ``settings.prefer_text_layer``): if the PDF has a
   real text layer, read the exact glyphs of the line. No OCR error.
2. **Raster OCR** (default, always available as a fallback): render the page
   to an image and OCR the bottom strip with Tesseract restricted to
   alphanumerics.

The green highlight box (if present) is still located and OCR'd separately —
its crop/confidence/raw text are returned for context/debugging — but it no
longer determines the SKU value itself.
"""
from __future__ import annotations

import base64
import logging
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import fitz  # PyMuPDF
import numpy as np
import pytesseract

from .config import settings
from .schemas import ExtractionResult

logger = logging.getLogger(__name__)

# A hyphen-joined alphanumeric code with at least 3 groups, e.g.
# U-1205-AGN-0-040L2600-SWD026-0001364
_FULL_LINE_RE = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+){2,}")


@dataclass
class _Region:
    x: int
    y: int
    w: int
    h: int

    @property
    def area(self) -> int:
        return self.w * self.h


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def extract_sku(pdf_bytes: bytes, page_number: int = 0) -> ExtractionResult:
    """Run the full pipeline on one page of a PDF and return the result."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if page_number >= doc.page_count:
            page_number = 0
        page = doc[page_number]
        warnings: List[str] = []

        # 1) Optional exact text-layer path.
        if settings.prefer_text_layer:
            tl = _extract_from_text_layer(page)
            if tl and tl.sku:
                return tl
            if tl:
                warnings.extend(tl.warnings)

        # 2) Raster OCR path.
        bgr = _render_page_to_bgr(page, settings.dpi)
        mask = _green_mask(bgr)
        regions = _find_green_regions(mask, settings.min_green_area_px)
        green_found = bool(regions)

        confidence: Optional[float] = None
        crop_b64: Optional[str] = None
        raw_ocr: Optional[str] = None

        if green_found:
            raw_ocr, confidence, crop = _ocr_region(bgr, regions[0])
            crop_b64 = _png_data_uri(crop)
        else:
            warnings.append("No green-highlighted region detected on this page.")

        # Full under-barcode line — prefer the exact text layer, fall back to OCR.
        full_line = _full_line_from_text_layer(page) or _ocr_full_bottom_line(bgr)

        # The SKU is a specific segment of that line (e.g. segment 5 of
        # "U-1205-AGN-0-040L2600-SWD026-0001364" -> "040L2600").
        sku = _nth_segment(full_line, settings.sku_segment_index, settings.sku_segment_separator)
        if not sku:
            if full_line:
                warnings.append(
                    f"Barcode line '{full_line}' has no segment "
                    f"{settings.sku_segment_index} when split on "
                    f"'{settings.sku_segment_separator}'."
                )
            else:
                warnings.append("Could not read the barcode line to extract the SKU.")

        if sku and settings.sku_regex and not re.fullmatch(settings.sku_regex, sku):
            warnings.append(
                f"Extracted SKU '{sku}' does not match the expected format "
                f"({settings.sku_regex})."
            )

        return ExtractionResult(
            sku=sku,
            full_line=full_line,
            method="ocr" if sku else "none",
            confidence=confidence,
            green_found=green_found,
            crop_png_b64=crop_b64,
            raw_ocr=raw_ocr,
            warnings=warnings,
        )
    finally:
        doc.close()


# --------------------------------------------------------------------------- #
# Raster rendering + green detection
# --------------------------------------------------------------------------- #
def _render_page_to_bgr(page: "fitz.Page", dpi: int) -> np.ndarray:
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    if pix.n == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def _green_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, settings.green_hsv_lower_arr, settings.green_hsv_upper_arr)
    # The black text sits on top of the highlight and punches holes in the mask.
    # Close them so the region becomes one solid box.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 15))
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)


def _find_green_regions(mask: np.ndarray, min_area: int) -> List[_Region]:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    regions = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w * h >= min_area:
            regions.append(_Region(x, y, w, h))
    regions.sort(key=lambda r: r.area, reverse=True)
    return regions


# --------------------------------------------------------------------------- #
# OCR
# --------------------------------------------------------------------------- #
def _ocr_region(
    bgr: np.ndarray, region: _Region, pad: int = 8
) -> Tuple[str, Optional[float], np.ndarray]:
    h, w = bgr.shape[:2]
    x0, y0 = max(0, region.x - pad), max(0, region.y - pad)
    x1, y1 = min(w, region.x + region.w + pad), min(h, region.y + region.h + pad)
    crop = bgr[y0:y1, x0:x1]

    prepared = _prepare_for_ocr(crop)
    # No tessedit_char_whitelist here: combined with the LSTM engine (the
    # default --oem 3 falls back to LSTM-only on installs without the legacy
    # tessdata), Tesseract reliably reports 0 confidence even for a fully
    # correct read once a whitelist is set -- a known engine limitation, not
    # a real signal. Stray non-alphanumeric characters (e.g. highlight-edge
    # artifacts) are filtered out by the caller instead, so nothing is lost
    # by dropping it, and the confidence score becomes meaningful again.
    config = f"--oem 3 --psm {settings.ocr_psm}"
    text, conf = _run_tesseract(prepared, config)
    return text, conf, crop


def _prepare_for_ocr(bgr_crop: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2GRAY)
    scale = settings.ocr_upscale
    if scale and scale != 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    # Black text on a bright green highlight -> Otsu gives clean black-on-white.
    _, binimg = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Tesseract expects dark text on light background.
    if float(np.mean(binimg)) < 127.0:
        binimg = cv2.bitwise_not(binimg)
    return binimg


def _run_tesseract(img: np.ndarray, config: str) -> Tuple[str, Optional[float]]:
    data = pytesseract.image_to_data(img, config=config, output_type=pytesseract.Output.DICT)
    tokens, confs = [], []
    for txt, conf in zip(data["text"], data["conf"]):
        t = (txt or "").strip()
        if not t:
            continue
        tokens.append(t)
        try:
            c = float(conf)
            if c >= 0:
                confs.append(c)
        except (TypeError, ValueError):
            pass
    text = "".join(tokens)  # the SKU is a single token
    mean_conf = round(sum(confs) / len(confs), 1) if confs else None
    return text, mean_conf


def _locate_bottom_text_band(bgr: np.ndarray, search_frac: float) -> Optional[Tuple[int, int]]:
    """Find the pixel-row range of the bottom-most line of ink (the code line
    under the barcode), distinct from the barcode's bars above it.

    A fixed-percentage crop of the tag's bottom strip risks sweeping in the
    barcode bars' tips along with the text — Tesseract then garbles the
    leading characters of the line (observed: "U-1205-AGN..." misread as
    "4205-AGN..."). Instead, scan the row-wise ink profile of the bottom
    ``search_frac`` of the image and take the last contiguous band of ink
    rows: the barcode's bars form an earlier, much taller band with a clear
    gap before the (shorter) text line.
    """
    h, w = bgr.shape[:2]
    y_start = int(h * (1 - search_frac))
    region = bgr[y_start:h, :]
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    _, binimg = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    row_ink = np.count_nonzero(binimg, axis=1)
    ink_threshold = max(2.0, 0.002 * w)
    ink_rows = row_ink > ink_threshold

    bands: List[Tuple[int, int]] = []
    start = 0
    in_band = False
    for i, has_ink in enumerate(ink_rows):
        if has_ink and not in_band:
            start, in_band = i, True
        elif not has_ink and in_band:
            bands.append((start, i))
            in_band = False
    if in_band:
        bands.append((start, len(ink_rows)))

    bands = [b for b in bands if (b[1] - b[0]) >= 4]  # drop stray noise specks
    if not bands:
        return None
    y0, y1 = bands[-1]
    return y_start + y0, y_start + y1


def _ocr_full_bottom_line(bgr: np.ndarray) -> Optional[str]:
    """Best-effort OCR of the whole code line under the barcode."""
    h, w = bgr.shape[:2]
    band = _locate_bottom_text_band(bgr, settings.text_line_search_frac)
    if band:
        y0, y1 = band
        pad = max(4, int((y1 - y0) * 0.4))
        y0, y1 = max(0, y0 - pad), min(h, y1 + pad)
        strip = bgr[y0:y1, 0:w]
    else:
        # Couldn't find a distinct text band — fall back to the old fixed crop.
        strip = bgr[int(h * 0.80):h, 0:w]

    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(
        gray, None, fx=settings.full_line_upscale, fy=settings.full_line_upscale,
        interpolation=cv2.INTER_CUBIC,
    )
    _, binimg = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if float(np.mean(binimg)) < 127.0:
        binimg = cv2.bitwise_not(binimg)
    config = "--oem 3 --psm 7 -c tessedit_char_whitelist=" + settings.ocr_whitelist + "-"
    text, _ = _run_tesseract(binimg, config)
    match = _FULL_LINE_RE.search(text.upper())
    return match.group(0) if match else (text.upper() or None)


# --------------------------------------------------------------------------- #
# Text-layer (exact) extraction
# --------------------------------------------------------------------------- #
def _extract_from_text_layer(page: "fitz.Page") -> Optional[ExtractionResult]:
    try:
        rects = _green_fill_rects(page)
        if not rects:
            return None
        full_line = _full_line_from_text_layer(page)
        sku = _nth_segment(full_line, settings.sku_segment_index, settings.sku_segment_separator)
        if not sku:
            return None
        return ExtractionResult(
            sku=sku,
            full_line=full_line,
            method="text-layer",
            confidence=100.0,
            green_found=True,
        )
    except Exception as exc:  # never let the exact path break the request
        logger.warning("Text-layer extraction failed: %s", exc)
        return None


def _green_fill_rects(page: "fitz.Page") -> List["fitz.Rect"]:
    rects: List["fitz.Rect"] = []
    try:
        for d in page.get_drawings():
            fill = d.get("fill")
            if fill and _is_greenish(fill) and d.get("rect"):
                rects.append(d["rect"])
    except Exception as exc:
        logger.debug("get_drawings failed: %s", exc)
    try:
        for annot in page.annots() or []:
            if annot.type[0] == 8:  # PDF_ANNOT_HIGHLIGHT
                colors = annot.colors or {}
                c = colors.get("stroke") or colors.get("fill")
                if c and _is_greenish(c):
                    rects.append(annot.rect)
    except Exception as exc:
        logger.debug("annots scan failed: %s", exc)
    rects.sort(key=lambda r: abs(r.get_area()), reverse=True)
    return rects


def _is_greenish(rgb01) -> bool:
    try:
        r, g, b = rgb01[0], rgb01[1], rgb01[2]
    except (TypeError, IndexError):
        return False
    return g > 0.5 and (g - r) > 0.15 and (g - b) > 0.15


def _full_line_from_text_layer(page: "fitz.Page") -> Optional[str]:
    text = (page.get_text("text") or "").upper()
    candidates = _FULL_LINE_RE.findall(text)
    return max(candidates, key=len) if candidates else None


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _clean_token(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    return cleaned or None


def _nth_segment(line: Optional[str], index: int, separator: str = "-") -> Optional[str]:
    """Return the `index`-th (1-based) segment of a separator-joined line.

    E.g. ``_nth_segment("U-1205-AGN-0-040L2600-SWD026-0001364", 5)`` -> ``"040L2600"``.
    """
    if not line or index < 1:
        return None
    parts = line.split(separator)
    if index > len(parts):
        return None
    return _clean_token(parts[index - 1])


def _png_data_uri(bgr: np.ndarray) -> Optional[str]:
    ok, buf = cv2.imencode(".png", bgr)
    if not ok:
        return None
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")
