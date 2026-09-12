"""Validate one scanned hangtag page (:class:`~.schemas.PageRow`) against the
POS masterlist.

1. **BRD_CODE** locates the masterlist row (same brand-code prefix match as
   :mod:`barcode_validation`).
2. That row's ``COLOR`` / ``DEP_DESC`` / ``UPRICE`` / ``ITEM NAME`` / ``SUP_CODE``
   columns are compared against what was printed on the tag:
   - COLOR / SUP_CODE: case-insensitive exact match (Unicode ligatures
     normalized first, e.g. PDF text "Aﬀogato" vs. masterlist "Affogato").
   - The tag's printed price (``PageRow.srp``, still labeled SRP since
     that's what's printed on the tag) is checked against the masterlist's
     **UPRICE** column, not its SRP column — the masterlist's SRP and
     UPRICE can genuinely differ per row (e.g. a bundle price), and UPRICE
     is the one that reflects what's actually charged. Numeric match
     (ignores "PHP"/commas/decimals formatting).
   - ITEM NAME / DEP_DESC: case-insensitive whole-word prefix match either
     way, since the masterlist sometimes carries a trailing suffix the tag
     doesn't print — e.g. tag ITEM NAME "DVL Mini Clutch Sling" vs.
     masterlist "DVL Mini Clutch Sling Bag" (the tag's name is a whole-word
     prefix of the masterlist's), or tag DEP_DESC "Men's" vs. masterlist
     "Men's Apparel" (either one can be the shorter side — both spellings
     mean the same department). Deliberately *not* plain substring
     containment: "Keanu Tote" must not match masterlist "Mini Keanu Tote"
     just because it appears inside it — that's a different, unrelated
     product (a Mini variant with its own BRD_CODE), and the tag's BRD_CODE
     pointing at it is exactly the kind of wrong-code case this check exists
     to catch.

   COLOR / DEP_DESC / SRP / SUP_CODE are blamed only on their own cell
   (``color_match`` etc.) — a mismatch there doesn't affect
   ``brand_code_matched``. ITEM NAME is different: BRD_CODE is the unique
   identifier ITEM NAME hangs off of in the masterlist, so a code that's
   found but maps to the wrong item name is still a bad code (wrong/
   mistyped BRD_CODE), not just a bad name — an item-name mismatch turns
   *both* the ITEM NAME cell red (``item_name_match``) *and* the BRD_CODE
   cell red (folded into ``brand_code_matched``).
3. The page's SKU segment is compared against the filename's date code (see
   :mod:`date_code`).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .barcode_validation import MasterlistStore, select_best_match
from .config import settings
from .schemas import PageRow, PageValidationResult
from .tag_parsing import normalize_quotes


def _norm(value: Optional[str]) -> str:
    """Case-insensitive, whitespace-trimmed, and Unicode-normalized (so a
    ligature glyph like "ﬀ" compares equal to plain "ff", and a "smart"
    apostrophe like tag PDF text's "Men's" compares equal to a POS
    masterlist CSV's plain-ASCII "Men's")."""
    return normalize_quotes(unicodedata.normalize("NFKC", (value or "")).strip().casefold())


def _norm_amount(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    cleaned = re.sub(r"[^\d.]", "", value)
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _leading_segments(line: Optional[str], count: int, separator: str) -> Optional[str]:
    if not line or count < 1:
        return None
    parts = line.split(separator)
    if len(parts) < count:
        return None
    value = separator.join(p.strip() for p in parts[:count]).upper()
    return value or None


def _word_prefix_match(a: str, b: str) -> bool:
    """True if the shorter of ``a``/``b`` is a *whole-word* prefix of the
    longer one — "dvl mini clutch sling" matches "dvl mini clutch sling bag"
    (next char after the shorter one is a space), but "keanu tote" does NOT
    match "mini keanu tote" (it's a substring, but not a prefix at all)."""
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if not longer.startswith(shorter):
        return False
    return len(longer) == len(shorter) or longer[len(shorter)] == " "


def _row_field(row: dict, *names: str) -> Optional[str]:
    """Case-insensitive lookup across a masterlist row's columns."""
    lowered = {k.strip().lower(): v for k, v in row.items()}
    for name in names:
        v = lowered.get(name.strip().lower())
        if v:
            return v.strip()
    return None


def validate_page_row(
    page: PageRow,
    masterlist: MasterlistStore,
    filename_date_code: Optional[str],
) -> PageValidationResult:
    issues: list[str] = []

    # find_brand_code() indexes the masterlist by its own brand_code_segment_count
    # prefix (default 3, e.g. "U-443-BLK"), which is *shorter* than BRD_CODE
    # (4 segments, "U-443-BLK-0") — look up that shorter prefix, not the full
    # BRD_CODE, or every row will (wrongly) come back unmatched. More than
    # one masterlist row can share that prefix (see select_best_match's
    # docstring), so pick the one whose full BRD_CODE actually matches this
    # page's rather than just whichever loaded first.
    lookup_code = _leading_segments(page.full_line, masterlist.brand_code_segment_count, masterlist.separator)
    matches = masterlist.find_brand_code(lookup_code) if lookup_code else []
    found = bool(matches)
    match = select_best_match(matches, page.brd_code)

    if not page.brd_code:
        issues.append("Could not determine BRD_CODE from the barcode line.")
    elif not found:
        issues.append(f"BRD_CODE '{page.brd_code}' was not found in {masterlist.csv_path.name}.")

    color_match = dep_desc_match = srp_match = item_name_match = sup_code_match = False

    if match:
        row = match.row
        ml_color = _row_field(row, *settings.color_columns)
        ml_dep = _row_field(row, *settings.department_columns)
        # Checked against UPRICE, not SRP — see module docstring.
        ml_srp = _row_field(row, *settings.uprice_columns)
        ml_item = _row_field(row, *settings.item_name_columns)
        ml_sup = _row_field(row, *settings.sup_code_columns)

        # Each field is checked — and blamed in `issues` — independently of
        # the others; a mismatch here does not affect brand_code_matched.
        color_match = bool(ml_color) and _norm(page.color) == _norm(ml_color)
        if not color_match:
            issues.append(f"COLOR '{page.color}' does not match masterlist COLOR '{ml_color}' for BRD_CODE '{page.brd_code}'.")

        # Whole-word-prefix match, same as ITEM NAME below — see module
        # docstring (tag "Men's" vs. masterlist "Men's Apparel", etc.).
        dep_desc_match = _word_prefix_match(_norm(page.dep_desc), _norm(ml_dep))
        if not dep_desc_match:
            issues.append(f"DEP_DESC '{page.dep_desc}' does not match masterlist DEP_DESC '{ml_dep}' for BRD_CODE '{page.brd_code}'.")

        page_amount, ml_amount = _norm_amount(page.srp), _norm_amount(ml_srp)
        srp_match = page_amount is not None and page_amount == ml_amount
        if not srp_match:
            issues.append(f"Price '{page.srp}' does not match masterlist UPRICE '{ml_srp}' for BRD_CODE '{page.brd_code}'.")

        page_item, ml_item_norm = _norm(page.item_name), _norm(ml_item)
        item_name_match = _word_prefix_match(page_item, ml_item_norm)
        if not item_name_match:
            issues.append(f"ITEM NAME '{page.item_name}' does not match masterlist ITEM NAME '{ml_item}' for BRD_CODE '{page.brd_code}'.")

        sup_code_match = bool(ml_sup) and _norm(page.sup_code) == _norm(ml_sup)
        if not sup_code_match:
            issues.append(f"SUP_CODE '{page.sup_code}' does not match masterlist SUP_CODE '{ml_sup}' for BRD_CODE '{page.brd_code}'.")

    filename_date_code_match = bool(
        filename_date_code and page.sku_segment
        and filename_date_code.strip().upper() == page.sku_segment.strip().upper()
    )
    if filename_date_code and page.sku_segment and not filename_date_code_match:
        issues.append(
            f"SKU segment '{page.sku_segment}' does not match the filename's date code '{filename_date_code}'."
        )

    # BRD_CODE is the unique identifier ITEM NAME hangs off of, so a code
    # that's found but maps to the wrong item name is still a bad code —
    # brand_code_matched (and therefore the BRD_CODE cell) reflects that,
    # same as "not found". COLOR/DEP_DESC/SRP/SUP_CODE stay their own cell's
    # problem only (see docstring).
    brand_code_matched = found and item_name_match

    all_passed = bool(
        brand_code_matched and color_match and dep_desc_match and srp_match and sup_code_match
        and (filename_date_code_match if filename_date_code else True)
    )

    return PageValidationResult(
        brand_code_matched=brand_code_matched,
        masterlist_match=match,
        color_match=color_match,
        dep_desc_match=dep_desc_match,
        srp_match=srp_match,
        item_name_match=item_name_match,
        sup_code_match=sup_code_match,
        filename_date_code=filename_date_code,
        filename_date_code_match=filename_date_code_match,
        all_checks_passed=all_passed,
        issues=issues,
    )
