"""Scan every page of a multi-page **apparel** hangtag PDF into a row of
structured data — same idea as the bag flow in :mod:`page_extraction`
(anchor on the barcode line and the SRP line, read everything else relative
to them, since the exact line order isn't fixed even within one tag
family), plus one extra field: **SIZE**.

Apparel tag fields (one page per size/color variant):

    Men's Apparel                 <- DEP_DESC
    Stuart Shorts                 <- ITEM NAME
    XS                             <- SIZE
    PHP 1,200                      <- SRP
    Khaki                          <- COLOR
    M-1304-KHA-1-040J2600-SWD122-0001398   <- barcode line (BRD_CODE / SUP_CODE / SKU segment)

SIZE is deliberately **not** read via a fixed line offset — the bag tag
families already proved that isn't reliable across layouts, and there's no
barcode-shaped or "PHP "-prefixed pattern to anchor it on the way SRP/the
barcode line are found. Instead a line is recognized as SIZE by matching its
content against the known labels loaded from
``reference/SWD-Hangtag-Format-SIZE.csv`` (:mod:`size_code`) — first a line
that's *entirely* a known label (e.g. a line reading just "XS"), then, if
that's not found, a standalone label appearing inside any not-yet-claimed
line (word-boundary match, so "S" doesn't fire on part of another word).

Everything else (barcode/SRP anchors, OCR fallback for pages with no text
layer, the filename item-name cross-check) is identical to the bag flow and
shared via :mod:`tag_parsing`.

:func:`parse_apparel_text` (the per-page line parser) takes plain text, not a
PDF page, so it's also reused directly by :mod:`live_apparel_scan` for the
camera-barcode + pasted-text live check — no PDF involved there at all.
"""
from __future__ import annotations

import logging
from typing import List, Optional

import fitz  # PyMuPDF

from .config import settings
from .schemas import ApparelPageRow
from .size_code import SizeCodeStore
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

# Shared with apparel_validation.py, which strips this specific warning
# once a masterlist match shows SIZE genuinely doesn't apply to this
# BRD_CODE (a bag) — a bare string literal duplicated in both places would
# silently stop matching if either one's wording ever drifted.
SIZE_NOT_FOUND_WARNING = "Could not find a line matching a known SIZE label (see reference/SWD-Hangtag-Format-SIZE.csv)."


def extract_apparel_pages(
    pdf_bytes: bytes,
    size_codes: SizeCodeStore,
    filename: Optional[str] = None,
) -> tuple[List[ApparelPageRow], int, List[str]]:
    """Scan every page of an apparel hangtag PDF. Returns ``(rows,
    pages_total, warnings)`` — one row per page that has a recognizable
    barcode line; pages without one (e.g. a cover page) are skipped and
    noted in ``warnings``. Filename item-name cross-check is the same as the
    bag flow (see :mod:`page_extraction`)."""
    filename_item_name = item_name_from_filename(filename)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    rows: List[ApparelPageRow] = []
    warnings: List[str] = []
    try:
        pages_total = doc.page_count
        for i in range(pages_total):
            page_number = i + 1
            page = doc[i]
            text = page.get_text() or ""
            method = "text-layer"

            if not text.strip():
                try:
                    text = ocr_page_text(page)
                    method = "ocr"
                except Exception as exc:
                    logger.warning("OCR fallback failed on page %d: %s", page_number, exc)
                    warnings.append(
                        f"Page {page_number}: no text layer, and the OCR fallback failed ({exc}) — skipped."
                    )
                    continue

            row = parse_apparel_text(text, page_number, size_codes, method)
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


def parse_apparel_text(
    text: str,
    page_number: int,
    size_codes: SizeCodeStore,
    method: str = "text-layer",
    known_barcode_idx: Optional[int] = None,
) -> Optional[ApparelPageRow]:
    """Parse one block of apparel-tag text (a PDF page's text layer/OCR
    output, or a live camera-scan + pasted-text combo — see
    :mod:`live_apparel_scan`) into an :class:`ApparelPageRow`, anchored on
    the barcode line and the SRP line as described in the module docstring.

    ``known_barcode_idx``, when given, is the (0-indexed, post-split) line
    that *is* the barcode line — skips searching for one via
    ``full_line_re()`` entirely. That search exists to *discover* which of
    several ambiguous lines is the barcode when scanning a PDF page; a live
    barcode scan has no such ambiguity (the user scanned it into its own
    field), and demanding it additionally match ``full_line_re()``'s strict
    shape (at least 6 hyphen-separated segments) means a real scan that
    reads fewer segments than the tag's full printed line — the physical
    barcode symbol itself may not encode every trailing segment — fails to
    parse at all, when a shorter BRD_CODE-only prefix would still be enough
    for a useful masterlist lookup. With ``known_barcode_idx`` set, whatever
    that line contains is trusted outright; ``leading_segments``/``segment``
    below already degrade to ``None`` gracefully for whichever trailing
    segments aren't present, rather than requiring all of them up front.

    Returns ``None`` if no line matches the expected barcode shape (or, with
    ``known_barcode_idx`` set, if that index is out of range)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None
    # A bare-bones layout can run the item name straight into its price on
    # one extracted line (e.g. "Eiden Sling PHP1,500") — split that apart
    # first so the SRP anchor below still finds it. See docstring.
    lines = split_merged_price_lines(lines)

    barcode_idx: Optional[int] = None
    full_line: Optional[str] = None
    if known_barcode_idx is not None:
        if 0 <= known_barcode_idx < len(lines):
            barcode_idx = known_barcode_idx
            full_line = lines[barcode_idx].upper()
    else:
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

    # SIZE, attempt 1: a line that's *entirely* a known size label (e.g. a
    # line reading just "XS"), found by content rather than position — see
    # module docstring. Found up front, ahead of the item-name/color anchors
    # below, so that when it does have its own line, that line is excluded
    # from the position math those anchors rely on (bags don't have a SIZE
    # field between ITEM NAME and COLOR, so a fixed "+2 lines" offset would
    # otherwise land on SIZE instead of COLOR whenever SIZE has its own line
    # there).
    size_idx: Optional[int] = None
    size: Optional[str] = None
    for i, ln in enumerate(lines):
        if i == barcode_idx:
            continue
        if size_codes.is_size_label(ln):
            size_idx = i
            size = ln.strip().upper()
            break

    # Item-name/color anchors, same logic as the bag flow, but computed over
    # the lines with the barcode line *and* (if found above) the dedicated
    # SIZE line excluded, so their positions don't shift the offsets.
    skip = {barcode_idx, size_idx} - {None}
    filtered = [(i, ln) for i, ln in enumerate(lines) if i not in skip]

    srp: Optional[str] = None
    srp_idx: Optional[int] = None
    srp_pos: Optional[int] = None
    for pos, (i, ln) in enumerate(filtered):
        m = SRP_RE.match(ln)
        if m:
            srp_pos, srp_idx, srp = pos, i, m.group(1)
            break

    # Item name: the line right after SRP — same anchor as the bag flow.
    item_idx: Optional[int] = None
    item_name: Optional[str] = None
    if srp_pos is not None and srp_pos + 1 < len(filtered):
        item_idx, item_name = filtered[srp_pos + 1]
    if item_name is None:
        item_name = line_at_offset(lines, barcode_idx, settings.page_item_name_line_offset)

    # Color, attempt 1: the line right after item name (SRP+2).
    color_idx: Optional[int] = None
    color: Optional[str] = None
    if srp_pos is not None and srp_pos + 2 < len(filtered):
        color_idx, color = filtered[srp_pos + 2]

    # DEP_DESC: the line immediately before or after the barcode line that
    # isn't already claimed.
    dep_idx: Optional[int] = None
    dep_desc: Optional[str] = None
    for idx in (barcode_idx - 1, barcode_idx + 1):
        if 0 <= idx < len(lines) and idx not in (item_idx, color_idx, srp_idx, size_idx):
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
    # play; re-derive all three from SRP's position within `filtered`
    # instead: item = SRP-1, dep_desc = SRP-2, color = SRP+1. Only kicks in
    # when there's room for a leading DEP_DESC line before item (srp_pos >=
    # 2) and SRP itself precedes the barcode.
    if item_idx == barcode_idx - 1 and srp_pos is not None and srp_idx is not None and srp_idx < barcode_idx and srp_pos >= 2:
        item_idx, item_name = filtered[srp_pos - 1]
        dep_idx, dep_desc = filtered[srp_pos - 2]
        if srp_pos + 1 < len(filtered):
            color_idx, color = filtered[srp_pos + 1]
        else:
            color_idx, color = None, None

    if dep_desc is None:
        dep_desc = line_at_offset(lines, barcode_idx, settings.page_dep_desc_line_offset)

    # Color, attempt 2 (SRP appeared too late for attempt 1, or not at all).
    if color is None and dep_idx is not None:
        candidate_idx = min(barcode_idx, dep_idx) - 1
        if 0 <= candidate_idx < len(lines) and candidate_idx not in (item_idx, srp_idx, dep_idx, barcode_idx, size_idx):
            color_idx = candidate_idx
            color = lines[candidate_idx]
    if color is None:
        color = line_at_offset(lines, barcode_idx, settings.page_color_line_offset)

    # SIZE, attempt 2 (no line was entirely a size label): a standalone size
    # label inside any other field's line — covers a layout where a SIZE
    # badge shares a line with another field (e.g. right next to the item
    # name, as in the reference mockup). Only the barcode and SRP lines are
    # excluded, since those are the two lines whose exact shape is already
    # relied on elsewhere; item name / color / DEP_DESC are still fair game
    # for an embedded size token.
    if size is None:
        for i, ln in enumerate(lines):
            if i in (barcode_idx, srp_idx):
                continue
            token = size_codes.find_label(ln)
            if token:
                size_idx = i
                size = token
                break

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
    if not size:
        warnings.append(SIZE_NOT_FOUND_WARNING)

    return ApparelPageRow(
        page_number=page_number,
        dep_desc=dep_desc,
        srp=srp,
        item_name=item_name,
        size=size,
        color=color,
        brd_code=brd_code,
        sup_code=sup_code,
        full_line=full_line,
        sku_segment=sku_segment,
        method=method,
        warnings=warnings,
    )
