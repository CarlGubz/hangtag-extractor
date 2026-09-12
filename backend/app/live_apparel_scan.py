"""Live single-tag apparel check: no PDF upload at all — the browser's
camera decodes the barcode printed on one physical hangtag, and the rest of
the tag's printed text (DEP_DESC / SRP / ITEM NAME / SIZE / COLOR) is typed
or pasted into a text box below it. The two are combined and parsed exactly
like one page of an apparel PDF scan (:func:`~.apparel_extraction.parse_apparel_text`),
then checked against the POS masterlist the same way
(:func:`~.apparel_validation.validate_apparel_page_row`) — meant for a quick
one-off counter check rather than a batch upload.
"""
from __future__ import annotations

from typing import Optional

from .apparel_extraction import parse_apparel_text
from .schemas import ApparelPageRow
from .size_code import SizeCodeStore

SOURCE_LABEL = "Live scan"


def parse_live_apparel_scan(
    barcode: Optional[str],
    text: Optional[str],
    size_codes: SizeCodeStore,
) -> Optional[ApparelPageRow]:
    """Combine the scanned barcode value (if any) with the pasted/typed tag
    text and parse it as one apparel tag. The barcode is placed on its own
    line ahead of the rest of the text so it's the line the barcode-shape
    regex finds even if the typed text also happens to contain something
    barcode-shaped — the camera's reading wins. Returns ``None`` if neither
    the barcode nor the text contains a recognizable barcode line."""
    barcode = (barcode or "").strip()
    body = text or ""
    combined = f"{barcode}\n{body}" if barcode else body
    return parse_apparel_text(combined, page_number=1, size_codes=size_codes, method="live-scan")
