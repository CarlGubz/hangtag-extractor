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
``tag_parsing.apply_filename_item_name``) — the correction is recorded in
``PageRow.warnings`` rather than applied silently.

The low-level line/segment/barcode/OCR helpers used here are shared with the
apparel flow (:mod:`apparel_extraction`) — see :mod:`tag_parsing`.
"""
from __future__ import annotations

import logging
from typing import List, Optional

import fitz  # PyMuPDF

from .config import settings
from .schemas import PageRow
from .tag_parsing import (
    SRP_RE,
    apply_filename_item_name,
    full_line_re,
    item_name_from_filename,
    leading_segments,
    line_at_offset,
    ocr_page_text,
    segment,
    split_merged_price_lines,
)

logger = logging.getLogger(__name__)


def extract_pages(pdf_bytes: bytes, filename: Optional[str] = None) -> tuple[List[PageRow], int, List[str]]:
    """Scan every page of the PDF. Returns ``(rows, pages_total, warnings)`` —
    one row per page that has a recognizable barcode line; pages without one
    (e.g. a cover page) are skipped and noted in ``warnings``. If ``filename``
    carries its own item-name segment (see module docstring) and it doesn't
    tally with a row's scanned item name, the filename's version replaces it
    (recorded in that row's ``warnings``)."""
    filename_item_name = item_name_from_filename(filename)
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
                    text = ocr_page_text(page)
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
                row = apply_filename_item_name(row, filename_item_name)
            rows.append(row)
        return rows, pages_total, warnings
    finally:
        doc.close()


def _parse_page(text: str, page_number: int, method: str = "text-layer") -> Optional[PageRow]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None
    # A bare-bones layout can run the item name straight into its price on
    # one extracted line (e.g. "Eiden Sling PHP1,500") — split that apart
    # first so the SRP anchor below still finds it. See
    # split_merged_price_lines's docstring.
    lines = split_merged_price_lines(lines)

    barcode_idx: Optional[int] = None
    full_line: Optional[str] = None
    barcode_re = full_line_re()
    for i, ln in enumerate(lines):
        if barcode_re.match(ln.upper()):
            barcode_idx = i
            full_line = ln.upper()
            break

    if barcode_idx is None:
        return None

    warnings: List[str] = []
    sep = settings.sku_segment_separator
    brd_code = leading_segments(full_line, settings.sku_segment_index - 1, sep)
    sup_code = segment(full_line, settings.date_code_segment_index, sep)
    sku_segment = segment(full_line, settings.sku_segment_index, sep)

    srp: Optional[str] = None
    srp_idx: Optional[int] = None
    for i, ln in enumerate(lines):
        m = SRP_RE.match(ln)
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
        item_name = line_at_offset(lines, barcode_idx, settings.page_item_name_line_offset)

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

    # "Leading block" layout: a plain tag with no design beyond the barcode
    # and the fields themselves can print DEP_DESC / ITEM NAME / SRP / COLOR
    # as one consecutive block *before* the barcode line — with item name
    # right *before* SRP, not after (e.g. "Unisex" / "Eiden Sling" /
    # "PHP1,500" / "Black" / <barcode>). The primary SRP+1 anchor above then
    # lands item name directly on the line right before the barcode —
    # leaving no room for COLOR in between — which never happens in any
    # known-good layout (there's always at least one field between item name
    # and the barcode there). That collision is the signal this layout is in
    # play; re-derive all three from SRP's position instead: item = SRP-1,
    # dep_desc = SRP-2, color = SRP+1. Only kicks in when there's room for a
    # leading DEP_DESC line before item (srp_idx >= 2) and SRP itself
    # precedes the barcode.
    if item_idx == barcode_idx - 1 and srp_idx is not None and srp_idx < barcode_idx and srp_idx >= 2:
        item_idx, item_name = srp_idx - 1, lines[srp_idx - 1]
        dep_idx, dep_desc = srp_idx - 2, lines[srp_idx - 2]
        if srp_idx + 1 < len(lines) and srp_idx + 1 != barcode_idx:
            color_idx, color = srp_idx + 1, lines[srp_idx + 1]
        else:
            color_idx, color = None, None

    if dep_desc is None:
        dep_desc = line_at_offset(lines, barcode_idx, settings.page_dep_desc_line_offset)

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
        color = line_at_offset(lines, barcode_idx, settings.page_color_line_offset)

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
