"""Scan every page of a multi-page hangtag PDF into a row of structured data.

Some tag families (one page per color variant) print everything as real PDF
text rather than requiring OCR — but the line order isn't fixed, even within
the same tag family. Three real layouts observed so far (same 8 logical
lines: 3 header lines, then SRP/ITEM/COLOR/DEP_DESC/barcode in some order):

    PHP 1,200                PHP 1,750                Chamoise
    DVL Mini Clutch Sling    Keanu Tote                Unisex
    Black                    Black                     U-1248-CMS-0-...-SWD031-...
    U-443-BLK-0-...-SWD031-  Unisex                     PHP 850
    Unisex                   U-1266-BLK-0-...-SWD027-   Mara Sleeve

    (SRP, ITEM, COLOR,       (SRP, ITEM, COLOR,        (COLOR, DEP_DESC,
     barcode, DEP_DESC)       DEP_DESC, barcode)         barcode, SRP, ITEM)

A fixed line-offset from the barcode line (the original approach here) reads
the wrong field on whichever layout it wasn't tuned for. Instead, two anchors
that both regexes reliably find regardless of position are used, and
everything else is read relative to *them*:

* **Barcode line** — a hyphen-joined alphanumeric code, e.g.
  ``U-443-BLK-0-040L2600-SWD031-0001371``. Gives:
  - **BRD_CODE** — leading segments before the SKU segment (segments
    1..``sku_segment_index - 1``), e.g. ``U-443-BLK-0``.
  - **SUP_CODE** — segment ``date_code_segment_index``, e.g. ``SWD031``.
  - **SKU segment** — segment ``sku_segment_index``, e.g. ``040L2600``.
* **SRP line** — the first line matching "PHP <amount>", anywhere on the
  page. **Item name** is consistently the line right after it in all three
  layouts above (even the third, where SRP sits near the *end*).
* **DEP_DESC** — whichever line immediately adjacent to the barcode line
  (before or after) isn't already the SRP/item/color line.
* **Color** — first tried as the line right *after* item name (works for the
  first two layouts). When that's out of range (the third layout, where SRP
  — and so item name — comes late), color is instead the line right
  *before* whichever of {barcode line, DEP_DESC line} comes first in the
  text — true in all three layouts, since color always immediately precedes
  that pair, on whichever side of the barcode line the pair falls.

If none of that resolves a field (e.g. no SRP line found at all — some
layout not yet seen), the configured line offsets (``page_item_name_line_offset``
etc.) are used as a last-resort fallback.

A page with no text layer at all (e.g. a genuinely scanned/rasterized tag,
as opposed to one authored with real PDF text) falls back to Tesseract OCR
of the whole page — same rendering pipeline as ``ocr.py``'s single-tag
flow, just OCR'ing the full page instead of one highlighted region — and
the OCR'd text is fed through the exact same line-parsing logic above.
``PageRow.method`` says which path a row came from (``"text-layer"`` or
``"ocr"``). A page with a real text layer but no line matching the barcode
pattern is skipped rather than also trying OCR — the text layer is
authoritative when it's present at all.

Finally, the filename itself (``Q4_Dec_2026_<Item Name>_<Supplier>.pdf``)
carries its own copy of the item name — a useful independent check, since a
typo baked into the tag's own PDF text (e.g. "Mara Sleeve" for what's
actually "Marta Sleeve") reads back the same wrong value every time no
matter how it's read. When the filename's item name doesn't tally with what
was read off the tag, the filename's version wins (see
``_apply_filename_item_name``) — the correction is recorded in
``PageRow.warnings`` rather than applied silently.
"""
from __future__ import annotations

import logging
import re
from typing import List, Optional

import cv2
import fitz  # PyMuPDF
import numpy as np
import pytesseract

from .config import settings
from .schemas import PageRow

logger = logging.getLogger(__name__)

# A price line, e.g. "PHP 1,200" or "₱1,200.00". Requires a leading digit
# (not just commas) right after the currency marker.
_SRP_RE = re.compile(r"^(?:PHP|₱)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_QUARTER_TOKEN_RE = re.compile(r"^Q[1-4]$", re.IGNORECASE)
_YEAR_TOKEN_RE = re.compile(r"^(?:19|20)\d{2}$")


def _norm(value: Optional[str]) -> str:
    """Case-insensitive, whitespace-trimmed comparison key."""
    return (value or "").strip().casefold()


def _word_prefix_match(a: str, b: str) -> bool:
    """True if the shorter of ``a``/``b`` is a *whole-word* prefix of the
    longer one (mirrors page_validation.py's item-name comparison, so
    "tally" means the same thing in both places)."""
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if not longer.startswith(shorter):
        return False
    return len(longer) == len(shorter) or longer[len(shorter)] == " "


def _item_name_from_filename(filename: Optional[str]) -> Optional[str]:
    """Pull the item-name segment out of a "Q4_Dec_2026_<Item Name>_<Supplier>.pdf"
    -style filename, e.g. "Q4_Dec_2026_Marta Sleeve_Suntaya.pdf" -> "Marta Sleeve".
    Returns None if the filename doesn't look like that convention (quarter/
    year tokens in the expected spots) — the cross-check is then skipped
    rather than guessing at an unrelated filename's shape."""
    if not filename:
        return None
    stem = filename.rsplit(".", 1)[0]
    parts = [p.strip() for p in stem.split("_") if p.strip()]
    if len(parts) < 5:
        return None
    if not _QUARTER_TOKEN_RE.match(parts[0]) or not _YEAR_TOKEN_RE.match(parts[2]):
        return None
    item = " ".join(parts[3:-1]).strip()
    return item or None


def _apply_filename_item_name(row: PageRow, filename_item_name: str) -> PageRow:
    """If the filename's item name doesn't tally with what was read off the
    tag, trust the filename and record the correction (never silently)."""
    if not row.item_name:
        return row.model_copy(update={
            "item_name": filename_item_name,
            "warnings": [
                *row.warnings,
                f"Item name not found on the tag — used the filename's '{filename_item_name}' instead.",
            ],
        })
    if _word_prefix_match(_norm(row.item_name), _norm(filename_item_name)):
        return row
    scanned = row.item_name
    return row.model_copy(update={
        "item_name": filename_item_name,
        "warnings": [
            *row.warnings,
            f"Item name mismatch: the tag reads '{scanned}', the filename says "
            f"'{filename_item_name}' — used the filename's.",
        ],
    })


def _full_line_re() -> re.Pattern:
    """A hyphen-joined alphanumeric code with enough segments to cover both
    configured indices, e.g. U-443-BLK-0-040L2600-SWD031-0001371. Built from
    current settings (not a module-level constant) so a line that's merely
    barcode-*shaped* but too short to actually contain the SKU/SUP_CODE
    segments (e.g. a stray hyphenated word or date range elsewhere on the
    tag) isn't mistaken for the real barcode line."""
    min_segments = max(settings.sku_segment_index, settings.date_code_segment_index)
    return re.compile(rf"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+){{{min_segments - 1},}}$")


def extract_pages(pdf_bytes: bytes, filename: Optional[str] = None) -> tuple[List[PageRow], int, List[str]]:
    """Scan every page of the PDF. Returns ``(rows, pages_total, warnings)`` —
    one row per page that has a recognizable barcode line; pages without one
    (e.g. a cover page) are skipped and noted in ``warnings``. If ``filename``
    carries its own item-name segment (see module docstring) and it doesn't
    tally with a row's scanned item name, the filename's version replaces it
    (recorded in that row's ``warnings``)."""
    filename_item_name = _item_name_from_filename(filename)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    rows: List[PageRow] = []
    warnings: List[str] = []
    try:
        pages_total = doc.page_count
        for i in range(pages_total):
            page_number = i + 1
            page = doc[i]
            text = page.get_text() or ""
            method = "text-layer"

            if not text.strip():
                # No text layer at all — this page is likely a scanned/rasterized
                # image rather than real PDF text. Fall back to OCR'ing the whole
                # page and parse its output the same way.
                try:
                    text = _ocr_page_text(page)
                    method = "ocr"
                except Exception as exc:
                    logger.warning("OCR fallback failed on page %d: %s", page_number, exc)
                    warnings.append(
                        f"Page {page_number}: no text layer, and the OCR fallback failed ({exc}) — skipped."
                    )
                    continue

            row = _parse_page(text, page_number, method)
            if row is None:
                if method == "ocr":
                    warnings.append(
                        f"Page {page_number}: no text layer; OCR'd the page but found no line matching "
                        "the expected barcode shape — skipped."
                    )
                else:
                    warnings.append(
                        f"Page {page_number}: has text but no line matched the expected barcode shape "
                        "— skipped."
                    )
                continue
            if filename_item_name:
                row = _apply_filename_item_name(row, filename_item_name)
            rows.append(row)
        return rows, pages_total, warnings
    finally:
        doc.close()


def _render_page_to_bgr(page: "fitz.Page", dpi: int) -> np.ndarray:
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    if pix.n == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def _ocr_page_text(page: "fitz.Page") -> str:
    """Full-page OCR fallback for a page with no text layer — renders the
    page to an image and reads the whole thing (Tesseract's own layout
    analysis) rather than one highlighted region or a single bottom strip,
    since a multi-page tag's fields are scattered across the page rather
    than confined to one line."""
    bgr = _render_page_to_bgr(page, settings.dpi)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    _, binimg = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if float(np.mean(binimg)) < 127.0:
        binimg = cv2.bitwise_not(binimg)
    # --psm 6: "a single uniform block of text" — a reasonable default for a
    # hangtag's stacked lines; tune via HT_PAGE_OCR_PSM if a tag family's
    # layout needs different segmentation.
    config = f"--oem 3 --psm {settings.page_ocr_psm}"
    return pytesseract.image_to_string(binimg, config=config) or ""


def _parse_page(text: str, page_number: int, method: str = "text-layer") -> Optional[PageRow]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None

    barcode_idx: Optional[int] = None
    full_line: Optional[str] = None
    full_line_re = _full_line_re()
    for i, ln in enumerate(lines):
        if full_line_re.match(ln.upper()):
            barcode_idx = i
            full_line = ln.upper()
            break

    if barcode_idx is None:
        return None

    warnings: List[str] = []
    sep = settings.sku_segment_separator
    brd_code = _leading_segments(full_line, settings.sku_segment_index - 1, sep)
    sup_code = _segment(full_line, settings.date_code_segment_index, sep)
    sku_segment = _segment(full_line, settings.sku_segment_index, sep)

    srp: Optional[str] = None
    srp_idx: Optional[int] = None
    for i, ln in enumerate(lines):
        m = _SRP_RE.match(ln)
        if m:
            srp_idx, srp = i, m.group(1)
            break

    # Item name: the line right after SRP — holds in every layout seen so
    # far, even the one where SRP sits near the end of the page.
    item_idx: Optional[int] = None
    item_name: Optional[str] = None
    if srp_idx is not None and srp_idx + 1 < len(lines) and srp_idx + 1 != barcode_idx:
        item_idx = srp_idx + 1
        item_name = lines[item_idx]
    if item_name is None:
        item_name = _line_at_offset(lines, barcode_idx, settings.page_item_name_line_offset)

    # Color, attempt 1: the line right after item name (SRP+2). Only valid
    # when SRP appears early on the page — out of range (or colliding with
    # the barcode line) when it doesn't, handled below instead.
    color_idx: Optional[int] = None
    color: Optional[str] = None
    if srp_idx is not None and srp_idx + 2 < len(lines) and srp_idx + 2 != barcode_idx:
        color_idx = srp_idx + 2
        color = lines[color_idx]

    # DEP_DESC: the line immediately before or after the barcode line that
    # isn't already claimed as the item name / color / SRP line.
    dep_idx: Optional[int] = None
    dep_desc: Optional[str] = None
    for idx in (barcode_idx - 1, barcode_idx + 1):
        if 0 <= idx < len(lines) and idx not in (item_idx, color_idx, srp_idx):
            dep_idx = idx
            dep_desc = lines[idx]
            break
    if dep_desc is None:
        dep_desc = _line_at_offset(lines, barcode_idx, settings.page_dep_desc_line_offset)

    # Color, attempt 2 (SRP appeared too late for attempt 1, or not at all):
    # color is the line right before whichever of {barcode line, DEP_DESC
    # line} comes first in the text — true in every layout seen so far,
    # since color always immediately precedes that pair.
    if color is None and dep_idx is not None:
        candidate_idx = min(barcode_idx, dep_idx) - 1
        if 0 <= candidate_idx < len(lines) and candidate_idx not in (item_idx, srp_idx, dep_idx, barcode_idx):
            color_idx = candidate_idx
            color = lines[candidate_idx]
    if color is None:
        color = _line_at_offset(lines, barcode_idx, settings.page_color_line_offset)

    if not brd_code:
        warnings.append(f"Could not determine BRD_CODE (segments 1-{settings.sku_segment_index - 1}) from the barcode line.")
    if not sup_code:
        warnings.append(f"Could not read barcode segment {settings.date_code_segment_index} (SUP_CODE).")
    if not item_name:
        warnings.append("Could not read the item name line.")
    if not dep_desc:
        warnings.append("Could not read the department line.")
    if not srp:
        warnings.append("Could not find a price line (e.g. 'PHP 1,200').")

    return PageRow(
        page_number=page_number,
        dep_desc=dep_desc,
        srp=srp,
        item_name=item_name,
        color=color,
        brd_code=brd_code,
        sup_code=sup_code,
        full_line=full_line,
        sku_segment=sku_segment,
        method=method,
        warnings=warnings,
    )


def _line_at_offset(lines: List[str], anchor: int, offset: int) -> Optional[str]:
    idx = anchor + offset
    if 0 <= idx < len(lines):
        return lines[idx]
    return None


def _segment(line: Optional[str], index: int, separator: str) -> Optional[str]:
    if not line or index < 1:
        return None
    parts = line.split(separator)
    if index > len(parts):
        return None
    value = parts[index - 1].strip().upper()
    return value or None


def _leading_segments(line: Optional[str], count: int, separator: str) -> Optional[str]:
    if not line or count < 1:
        return None
    parts = line.split(separator)
    if len(parts) < count:
        return None
    value = separator.join(p.strip() for p in parts[:count]).upper()
    return value or None
