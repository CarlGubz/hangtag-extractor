"""Validate one scanned apparel hangtag page
(:class:`~.schemas.ApparelPageRow`) against the POS masterlist.

Same checks as the bag flow (:mod:`page_validation`) — BRD_CODE locates the
masterlist row, then COLOR / DEP_DESC / UPRICE / ITEM NAME / SUP_CODE are
compared — plus one more: **SIZE**. DEP_DESC, like ITEM NAME, is a
case-insensitive whole-word-prefix match either way (not full equality): tag
"Men's" and masterlist "Men's Apparel" (or the reverse) are the same
department, just spelled to different lengths.

The masterlist's own SIZE column holds the SIZE-SKU *code* (e.g. "1"), not
the label printed on the tag ("XS") — see
``reference/SWD-Hangtag-Format-SIZE.csv`` / :mod:`size_code`. So the tag's
SIZE label is converted to its SKU first and compared against that column;
as a fallback (in case a particular masterlist row was entered with the
label itself rather than the code), the raw label is also compared directly.

**Flexible about bag vs. apparel, per row:** both tag families share one
masterlist, and BRD_CODE already located the single correct row for this
exact tag — so whether SIZE even applies is read straight off that row's
own SIZE column rather than assumed from which upload panel or scan flow
was used. A real SIZE-SKU code (e.g. "1".."6") means this BRD_CODE is an
apparel item and SIZE is checked for real; "0" (or blank) is this POS's way
of marking "not applicable" — this BRD_CODE is actually a *bag*, which
never carries a SIZE column at all, and SIZE is treated as automatically
satisfied rather than flagged missing. That's what lets a bag-shaped
barcode (scanned live, or a bag tag mistakenly run through the apparel PDF
upload) check out cleanly through this same apparel-shaped path.

Like COLOR / DEP_DESC / SRP / SUP_CODE, a SIZE mismatch is blamed only on
its own cell (``size_match``) — it doesn't affect ``brand_code_matched``.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .apparel_extraction import SIZE_NOT_FOUND_WARNING
from .barcode_validation import MasterlistStore, select_best_match
from .config import settings
from .schemas import ApparelPageRow, ApparelPageValidationResult, MasterlistMatch
from .size_code import SizeCodeStore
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
    longer one — mirrors page_validation.py's item-name comparison."""
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if not longer.startswith(shorter):
        return False
    return len(longer) == len(shorter) or longer[len(shorter)] == " "


def row_field(row: dict, *names: str) -> Optional[str]:
    """Case-insensitive lookup across a masterlist row's columns. Public —
    also used by :mod:`live_apparel_scan` to format a masterlist match's
    fields for the live-scan text box's autofill."""
    lowered = {k.strip().lower(): v for k, v in row.items()}
    for name in names:
        v = lowered.get(name.strip().lower())
        if v:
            return v.strip()
    return None


def is_size_applicable(match: Optional[MasterlistMatch]) -> bool:
    """False when the matched masterlist row's own SIZE column is "0" (or
    blank) — this POS's way of marking "not applicable", i.e. this BRD_CODE
    is actually a *bag*, which never carries a SIZE at all (see the SIZE
    section of the module docstring). True when there's no match yet to go
    on (nothing to rule SIZE out with) or the row genuinely has a real
    SIZE-SKU code on file."""
    if match is None:
        return True
    ml_size = (row_field(match.row, *settings.size_columns) or "").strip().upper()
    return ml_size not in ("", "0")


def drop_size_warning_if_not_applicable(row: ApparelPageRow, match: Optional[MasterlistMatch]) -> ApparelPageRow:
    """Once the masterlist match shows a tag's BRD_CODE is actually a bag —
    SIZE not applicable at all — apparel_extraction.py's "no SIZE line
    found" warning stops being useful information and starts reading like a
    real problem when it isn't one (this is exactly what a bag tag is
    supposed to look like: no SIZE, ever). Strips just that one warning in
    that case; every other warning is left alone. A no-op when SIZE does
    apply, or the row never carried that warning to begin with."""
    if is_size_applicable(match) or SIZE_NOT_FOUND_WARNING not in row.warnings:
        return row
    return row.model_copy(update={"warnings": [w for w in row.warnings if w != SIZE_NOT_FOUND_WARNING]})


def validate_apparel_page_row(
    page: ApparelPageRow,
    masterlist: MasterlistStore,
    size_codes: SizeCodeStore,
    filename_date_code: Optional[str],
    check_sup_code: bool = True,
) -> ApparelPageValidationResult:
    issues: list[str] = []

    # find_brand_code() indexes the masterlist by its own brand_code_segment_count
    # prefix, which is shorter than the full BRD_CODE — look up that shorter
    # prefix, not the full BRD_CODE, or every row will (wrongly) come back
    # unmatched. That prefix can still match more than one masterlist row —
    # apparel lists one row per SIZE, with the SIZE-SKU digit as BRD_CODE's
    # own trailing segment (e.g. "M-1303-CLT-1".."M-1303-CLT-6"), all of
    # which share the "M-1303-CLT" prefix — so select_best_match() picks the
    # one whose full BRD_CODE actually matches this page's, not just
    # whichever loaded first (see its docstring).
    lookup_code = _leading_segments(page.full_line, masterlist.brand_code_segment_count, masterlist.separator)
    matches = masterlist.find_brand_code(lookup_code) if lookup_code else []
    found = bool(matches)
    match = select_best_match(matches, page.brd_code)

    if not page.brd_code:
        issues.append("Could not determine BRD_CODE from the barcode line.")
    elif not found:
        issues.append(f"BRD_CODE '{page.brd_code}' was not found in {masterlist.csv_path.name}.")

    color_match = dep_desc_match = srp_match = item_name_match = sup_code_match = size_match = False

    if match:
        row = match.row
        ml_color = row_field(row, *settings.color_columns)
        ml_dep = row_field(row, *settings.department_columns)
        # Checked against UPRICE, not SRP — see page_validation.py docstring.
        ml_srp = row_field(row, *settings.uprice_columns)
        ml_item = row_field(row, *settings.item_name_columns)
        ml_sup = row_field(row, *settings.sup_code_columns)
        ml_size = row_field(row, *settings.size_columns)

        color_match = bool(ml_color) and _norm(page.color) == _norm(ml_color)
        if not color_match:
            issues.append(f"COLOR '{page.color}' does not match masterlist COLOR '{ml_color}' for BRD_CODE '{page.brd_code}'.")

        # Whole-word-prefix match, same as ITEM NAME below — a tag can print
        # a shorter department label than the masterlist's (e.g. tag "Men's"
        # vs. masterlist "Men's Apparel", or the reverse) and still mean the
        # same department.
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

        # SUP_CODE is barcode-line segment `date_code_segment_index` — for
        # the live barcode-scan flow specifically, a real camera scan can
        # read fewer segments than the tag's full printed line (see
        # live_apparel_scan.py), leaving this segment blank through no
        # fault of the tag itself; `check_sup_code=False` (passed by that
        # flow only — the PDF upload flows always check it for real) skips
        # this comparison entirely rather than flag a segment the scan
        # never had a chance to read.
        if check_sup_code:
            sup_code_match = bool(ml_sup) and _norm(page.sup_code) == _norm(ml_sup)
            if not sup_code_match:
                issues.append(f"SUP_CODE '{page.sup_code}' does not match masterlist SUP_CODE '{ml_sup}' for BRD_CODE '{page.brd_code}'.")
        else:
            sup_code_match = True

        # SIZE: this is where "bag" vs "apparel" actually gets decided, per
        # *row*, not per upload panel — the two tag families share this one
        # masterlist, and BRD_CODE already located the one correct row for
        # this exact tag, so what that row's own SIZE column holds is the
        # ground truth for whether SIZE even applies here:
        #   - A real SIZE-SKU code (e.g. "1".."6") -> an apparel item. Check
        #     it for real: convert the tag's printed label to its SKU first
        #     (masterlist stores the code, not the label "XS"); also accept
        #     a masterlist row entered with the label itself, as a fallback.
        #   - "0" (or blank) -> this POS's way of marking "not applicable",
        #     i.e. this BRD_CODE is actually a *bag* — bags don't carry a
        #     SIZE column at all. SIZE simply isn't a real field to check
        #     for this row, regardless of whether the tag happens to have
        #     scanned a SIZE line or not (bag-shaped tags never print one).
        # This makes the live-scan / apparel-upload flows flexible about
        # which family a given BRD_CODE actually belongs to — no need to
        # know ahead of time; the masterlist row itself says so.
        if not is_size_applicable(match):
            size_match = True
        else:
            ml_size_norm = (ml_size or "").strip().upper()
            tag_sku = size_codes.to_sku(page.size)
            size_match = (
                (bool(tag_sku) and ml_size_norm == tag_sku.strip().upper())
                or (bool(page.size) and ml_size_norm == page.size.strip().upper())
            )
        if not size_match:
            issues.append(f"SIZE '{page.size}' does not match masterlist SIZE '{ml_size}' for BRD_CODE '{page.brd_code}'.")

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
    # same rule as the bag flow. COLOR/DEP_DESC/SRP/SUP_CODE/SIZE stay their
    # own cell's problem only.
    brand_code_matched = found and item_name_match

    all_passed = bool(
        brand_code_matched and color_match and dep_desc_match and srp_match and sup_code_match and size_match
        and (filename_date_code_match if filename_date_code else True)
    )

    return ApparelPageValidationResult(
        brand_code_matched=brand_code_matched,
        masterlist_match=match,
        color_match=color_match,
        dep_desc_match=dep_desc_match,
        srp_match=srp_match,
        item_name_match=item_name_match,
        size_match=size_match,
        sup_code_match=sup_code_match,
        filename_date_code=filename_date_code,
        filename_date_code_match=filename_date_code_match,
        all_checks_passed=all_passed,
        issues=issues,
    )
