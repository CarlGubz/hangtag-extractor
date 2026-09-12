"""Live single-tag apparel check: no PDF upload at all — the browser's
camera decodes the barcode printed on one physical hangtag, and the rest of
the tag's printed text (DEP_DESC / SRP / ITEM NAME / SIZE / COLOR) is typed
or pasted into a text box below it. The two are combined and parsed exactly
like one page of an apparel PDF scan (:func:`~.apparel_extraction.parse_apparel_text`),
then checked against the POS masterlist the same way
(:func:`~.apparel_validation.validate_apparel_page_row`) — meant for a quick
one-off counter check rather than a batch upload.

:func:`lookup_apparel_masterlist` + :func:`suggested_text_from_match` back
the autofill step: once the barcode alone resolves to a masterlist row, its
known DEP_DESC/SIZE/SRP/ITEM NAME/COLOR are formatted into the same shape as
the text box expects, so checking a tag starts from what the masterlist
already has on file instead of an empty box — the user reviews it against
the physical tag and corrects whatever's actually different before checking.
"""
from __future__ import annotations

from typing import Optional

from .apparel_extraction import parse_apparel_text
from .apparel_validation import row_field, validate_apparel_page_row
from .barcode_validation import MasterlistStore
from .config import settings
from .schemas import ApparelPageRow, MasterlistMatch
from .size_code import SizeCodeStore

SOURCE_LABEL = "Live scan"


def parse_live_apparel_scan(
    barcode: Optional[str],
    text: Optional[str],
    size_codes: SizeCodeStore,
) -> Optional[ApparelPageRow]:
    """Combine the scanned barcode value (if any) with the pasted/typed tag
    text and parse it as one apparel tag.

    The barcode is placed on its own line ahead of the rest of the text, and
    — when present — passed to ``parse_apparel_text`` as ``known_barcode_idx``
    (it's always line 0 once prepended) so it's trusted directly as the
    barcode line rather than needing to additionally match
    ``full_line_re()``'s strict "looks like a full barcode line" shape.
    That match-based search exists only to *discover* which line is the
    barcode among a PDF page's several ambiguous lines; here there's no such
    ambiguity to resolve, and requiring it anyway means a real scan reading
    fewer segments than the tag's full printed line (the physical barcode
    symbol may not encode every trailing segment) would otherwise fail to
    find *anything* in the POS masterlist — including a perfectly usable
    partial BRD_CODE — the same way a bag or apparel PDF scan reliably does.

    Returns ``None`` if neither the barcode nor the text contains a
    recognizable barcode line."""
    barcode = (barcode or "").strip()
    body = text or ""
    combined = f"{barcode}\n{body}" if barcode else body
    return parse_apparel_text(
        combined,
        page_number=1,
        size_codes=size_codes,
        method="live-scan",
        known_barcode_idx=0 if barcode else None,
    )


def lookup_apparel_masterlist(
    barcode: str,
    masterlist: MasterlistStore,
    size_codes: SizeCodeStore,
) -> Optional[MasterlistMatch]:
    """Look up what the POS masterlist has on file for a scanned barcode
    *alone*, with no pasted text at all — the same BRD_CODE lookup
    ``validate_apparel_page_row`` does during a real check, just run ahead
    of time so the text box can be pre-filled with the answer instead of
    starting empty. Returns ``None`` if the barcode doesn't parse to a
    BRD_CODE, or that BRD_CODE isn't in the masterlist."""
    row = parse_live_apparel_scan(barcode, "", size_codes)
    if row is None:
        return None
    validation = validate_apparel_page_row(row, masterlist, size_codes, None)
    return validation.masterlist_match


def suggested_text_from_match(match: MasterlistMatch, size_codes: SizeCodeStore) -> str:
    """Format a masterlist match's DEP_DESC / SIZE / SRP / ITEM NAME / COLOR
    as tag-style lines, in an order (DEP_DESC, SIZE, SRP, ITEM NAME, COLOR)
    chosen to reliably round-trip back through ``parse_apparel_text``'s
    primary SRP-anchored reading once combined with the scanned barcode
    (which is always line 0 in the live-scan flow — see
    ``parse_live_apparel_scan``): item name right *after* SRP is the anchor
    every layout agrees on, so this order needs no layout-specific fallback
    to parse itself back correctly.

    The SIZE line is omitted for a masterlist SIZE of "0"/blank (this POS's
    "not applicable" convention — see ``apparel_validation.py``) or a SKU
    with no matching label in the SIZE reference CSV.
    """
    dep = row_field(match.row, *settings.department_columns) or ""
    item = row_field(match.row, *settings.item_name_columns) or ""
    color = row_field(match.row, *settings.color_columns) or ""
    srp = row_field(match.row, *settings.uprice_columns) or ""
    size_sku = (row_field(match.row, *settings.size_columns) or "").strip()
    size_label = size_codes.to_label(size_sku) if size_sku and size_sku != "0" else None

    lines = [dep]
    if size_label:
        lines.append(size_label)
    if srp:
        lines.append(f"PHP {srp}")
    lines.append(item)
    lines.append(color)
    return "\n".join(ln for ln in lines if ln)
