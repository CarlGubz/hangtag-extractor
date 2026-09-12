"""Low-level parsing helpers shared by every "one page per variant" hangtag
scan (currently the bag flow in :mod:`page_extraction` and the apparel flow
in :mod:`apparel_extraction`): the barcode-line regex, the SRP-line regex,
line/segment slicing, the OCR-rendering fallback, and the filename
item-name cross-check. Kept in one place so a fix to how any of these is
read (e.g. a new barcode shape) benefits every tag family at once instead of
drifting between copies.
"""
from __future__ import annotations

import logging
import re
from typing import Any, List, Optional

import cv2
import fitz  # PyMuPDF
import numpy as np
import pytesseract

from .config import settings

logger = logging.getLogger(__name__)

# A price line, e.g. "PHP 1,200" or "₱1,200.00". Requires a leading digit
# (not just commas) right after the currency marker.
SRP_RE = re.compile(r"^(?:PHP|₱)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
# Same price shape, but without the "^" anchor — used only to *find* a price
# embedded partway through a line (see split_merged_price_lines below); "^"
# would also block re.search() from matching anywhere but the very start,
# same as re.match(), since Python only lifts that for re.MULTILINE mode.
_SRP_ANYWHERE_RE = re.compile(r"(?:PHP|₱)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
QUARTER_TOKEN_RE = re.compile(r"^Q[1-4]$", re.IGNORECASE)
YEAR_TOKEN_RE = re.compile(r"^(?:19|20)\d{2}$")

# A hangtag's PDF text often uses "smart"/typographic quotes (e.g. "Men's" as
# U+2019, not a plain apostrophe) while a hand-typed POS masterlist CSV
# almost always uses the plain ASCII ones — comparing them without
# normalizing first fails at the very character an otherwise-identical
# string differs on. NFKC (used alongside this in every _norm() below)
# does *not* fold these: U+2019 and U+0027 aren't Unicode compatibility
# equivalents of each other, just visually similar.
_QUOTE_TRANSLATION = str.maketrans({
    "‘": "'",  # ‘ LEFT SINGLE QUOTATION MARK
    "’": "'",  # ’ RIGHT SINGLE QUOTATION MARK (the common "smart apostrophe")
    "‚": "'",  # ‚ SINGLE LOW-9 QUOTATION MARK
    "‛": "'",  # ‛ SINGLE HIGH-REVERSED-9 QUOTATION MARK
    "′": "'",  # ′ PRIME
    "“": '"',  # “ LEFT DOUBLE QUOTATION MARK
    "”": '"',  # ” RIGHT DOUBLE QUOTATION MARK
    "„": '"',  # „ DOUBLE LOW-9 QUOTATION MARK
    "″": '"',  # ″ DOUBLE PRIME
})


def normalize_quotes(value: str) -> str:
    """Fold typographic quote/apostrophe variants to their plain ASCII
    equivalents (see ``_QUOTE_TRANSLATION`` above)."""
    return value.translate(_QUOTE_TRANSLATION)


def split_merged_price_lines(lines: List[str]) -> List[str]:
    """Split out an SRP price that's stuck onto the *end* of another field's
    line instead of having a line of its own.

    A plain, no-frills tag layout (just the field text plus the barcode —
    no other design elements) can render the item name and its price close
    enough together that PyMuPDF's text extraction returns them as one
    line, e.g. ``"Eiden Sling PHP1,500"`` instead of two separate lines
    ``"Eiden Sling"`` / ``"PHP1,500"``. Every anchor below keys off SRP being
    its *own* line — ``SRP_RE`` only matches at the very start of a line —
    so a merged line like that makes SRP invisible entirely, which then
    cascades into every other field: item name and color both end up
    reading that one merged line's full garbage text, and DEP_DESC gets
    dragged off onto some unrelated adjacent line trying to compensate.

    So before any anchor runs, every line is checked for an embedded price
    that *isn't* already at the start (``SRP_RE.search`` finding a match
    past position 0) and split into two: the text before the price, and the
    price itself. Downstream, that's indistinguishable from a tag whose
    price genuinely had its own line to begin with — the normal SRP anchor
    (and everything relative to it) just works.
    """
    result: List[str] = []
    for ln in lines:
        if SRP_RE.match(ln):
            result.append(ln)  # already its own clean price line
            continue
        m = _SRP_ANYWHERE_RE.search(ln)
        if m and m.start() > 0:
            before = ln[: m.start()].strip()
            if before:
                result.append(before)
            result.append(ln[m.start():].strip())
        else:
            result.append(ln)
    return result


def norm(value: Optional[str]) -> str:
    """Case-insensitive, whitespace-trimmed comparison key."""
    return normalize_quotes((value or "").strip().casefold())


def word_prefix_match(a: str, b: str) -> bool:
    """True if the shorter of ``a``/``b`` is a *whole-word* prefix of the
    longer one (mirrors the validation modules' item-name comparison, so
    "tally" means the same thing everywhere)."""
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if not longer.startswith(shorter):
        return False
    return len(longer) == len(shorter) or longer[len(shorter)] == " "


def item_name_from_filename(filename: Optional[str]) -> Optional[str]:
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
    if not QUARTER_TOKEN_RE.match(parts[0]) or not YEAR_TOKEN_RE.match(parts[2]):
        return None
    item = " ".join(parts[3:-1]).strip()
    return item or None


def apply_filename_item_name(row: Any, filename_item_name: str) -> Any:
    """If the filename's item name doesn't tally with what was read off the
    tag, trust the filename and record the correction (never silently).
    Works for any row model with ``item_name`` / ``warnings`` fields
    (:class:`~.schemas.PageRow` or :class:`~.schemas.ApparelPageRow`)."""
    if not row.item_name:
        return row.model_copy(update={
            "item_name": filename_item_name,
            "warnings": [
                *row.warnings,
                f"Item name not found on the tag — used the filename's '{filename_item_name}' instead.",
            ],
        })
    if word_prefix_match(norm(row.item_name), norm(filename_item_name)):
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


def full_line_re() -> re.Pattern:
    """A hyphen-joined alphanumeric code with enough segments to cover both
    configured indices, e.g. U-443-BLK-0-040L2600-SWD031-0001371. Built from
    current settings (not a module-level constant) so a line that's merely
    barcode-*shaped* but too short to actually contain the SKU/SUP_CODE
    segments (e.g. a stray hyphenated word or date range elsewhere on the
    tag) isn't mistaken for the real barcode line."""
    min_segments = max(settings.sku_segment_index, settings.date_code_segment_index)
    return re.compile(rf"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+){{{min_segments - 1},}}$")


def line_at_offset(lines: List[str], anchor: int, offset: int) -> Optional[str]:
    idx = anchor + offset
    if 0 <= idx < len(lines):
        return lines[idx]
    return None


def segment(line: Optional[str], index: int, separator: str) -> Optional[str]:
    if not line or index < 1:
        return None
    parts = line.split(separator)
    if index > len(parts):
        return None
    value = parts[index - 1].strip().upper()
    return value or None


def leading_segments(line: Optional[str], count: int, separator: str) -> Optional[str]:
    if not line or count < 1:
        return None
    parts = line.split(separator)
    if len(parts) < count:
        return None
    value = separator.join(p.strip() for p in parts[:count]).upper()
    return value or None


def render_page_to_bgr(page: "fitz.Page", dpi: int) -> np.ndarray:
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    if pix.n == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def ocr_page_text(page: "fitz.Page") -> str:
    """Full-page OCR fallback for a page with no text layer — renders the
    page to an image and reads the whole thing (Tesseract's own layout
    analysis) rather than one highlighted region or a single bottom strip,
    since a multi-page tag's fields are scattered across the page rather
    than confined to one line."""
    bgr = render_page_to_bgr(page, settings.dpi)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    _, binimg = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if float(np.mean(binimg)) < 127.0:
        binimg = cv2.bitwise_not(binimg)
    # --psm 6: "a single uniform block of text" — a reasonable default for a
    # hangtag's stacked lines; tune via HT_PAGE_OCR_PSM if a tag family's
    # layout needs different segmentation.
    config = f"--oem 3 --psm {settings.page_ocr_psm}"
    return pytesseract.image_to_string(binimg, config=config) or ""
