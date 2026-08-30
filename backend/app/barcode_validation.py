"""Validate an extracted barcode line against business rules.

Checks are derived from segments of the full barcode line (hyphen-joined by
default), e.g. for ``U-1205-AGN-0-040L2600-SWD026-0001364``:

1. **Brand code** — the leading segments (default: first 3, "U-1205-AGN")
   must appear in the ``BRD_CODE`` column of the POS masterlist CSV. The
   masterlist's BRD_CODE is usually a few segments longer (e.g.
   "U-1205-AGN-0"), so this matches on the *leading* segments of BRD_CODE,
   not full equality. Finding it also locates the masterlist row used below.
2. **Price / department / color / item name** — surfaced from that same
   matched row's ``UPRICE`` / ``DEP_DESC`` / ``COLOR`` / ``ITEM NAME``
   columns (e.g. "P850" / "Unisex" / "Army Green" / "DVL Chibi") and flagged
   if any of them is blank in the masterlist.
3. **SKU segment** — segment ``sku_segment_index`` (default 5, "040L2600")
   must appear in the uploaded file's *filename*.
4. **Date-code segment** — segment ``date_code_segment_index`` (default 6,
   "SWD026") must appear in the uploaded file's *filename*.

The trailing serial-number segment (e.g. "0001364") isn't checked against
anything — it's disregarded.

Call :meth:`MasterlistStore.reload` to pick up file changes without
restarting the server.
"""
from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Dict, List, Optional

from .schemas import BarcodeValidationResult, MasterlistMatch

logger = logging.getLogger(__name__)


class MasterlistStore:
    """Loads the POS masterlist CSV and indexes it by brand-code prefix."""

    def __init__(
        self,
        csv_path: Path,
        brd_code_columns: List[str],
        brand_code_segment_count: int,
        separator: str = "-",
        *,
        uprice_columns: Optional[List[str]] = None,
        department_columns: Optional[List[str]] = None,
        color_columns: Optional[List[str]] = None,
        item_name_columns: Optional[List[str]] = None,
    ) -> None:
        self.csv_path = Path(csv_path)
        self.brd_code_columns = brd_code_columns
        self.brand_code_segment_count = brand_code_segment_count
        self.separator = separator
        self.uprice_columns = uprice_columns or []
        self.department_columns = department_columns or []
        self.color_columns = color_columns or []
        self.item_name_columns = item_name_columns or []

        self._index: Dict[str, List[Dict[str, str]]] = {}
        self._brd_col: Optional[str] = None
        self._price_col: Optional[str] = None
        self._dept_col: Optional[str] = None
        self._color_col: Optional[str] = None
        self._item_col: Optional[str] = None
        self.reload()

    def reload(self) -> None:
        index: Dict[str, List[Dict[str, str]]] = {}
        brd_col: Optional[str] = None
        if not self.csv_path.exists():
            logger.warning("POS masterlist not found: %s", self.csv_path)
            self._index = {}
            self._brd_col = self._price_col = self._dept_col = self._color_col = self._item_col = None
            return

        with self.csv_path.open("r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            brd_col = self._detect_column(fieldnames, self.brd_code_columns)
            self._price_col = self._detect_column(fieldnames, self.uprice_columns)
            self._dept_col = self._detect_column(fieldnames, self.department_columns)
            self._color_col = self._detect_column(fieldnames, self.color_columns)
            self._item_col = self._detect_column(fieldnames, self.item_name_columns)

            if brd_col is None:
                logger.warning("No BRD_CODE-like column found in %s", self.csv_path.name)
            else:
                for row in reader:
                    code = (row.get(brd_col) or "").strip().upper()
                    if not code:
                        continue
                    clean_row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
                    index.setdefault(self._prefix(code), []).append(clean_row)

        self._index = index
        self._brd_col = brd_col
        logger.info(
            "Loaded %d brand-code prefixes (BRD_CODE column: %s) from %s",
            len(index), brd_col, self.csv_path.name,
        )

    @staticmethod
    def _detect_column(fieldnames: List[str], candidates: List[str]) -> Optional[str]:
        lowered = {(fn or "").strip().lower(): fn for fn in fieldnames}
        for candidate in candidates:
            if candidate.strip().lower() in lowered:
                return lowered[candidate.strip().lower()]
        return None

    def _prefix(self, code: str) -> str:
        parts = code.split(self.separator)
        return self.separator.join(p.strip() for p in parts[: self.brand_code_segment_count])

    def find_brand_code(self, brand_code: str) -> List[MasterlistMatch]:
        if not brand_code or not self._brd_col:
            return []
        rows = self._index.get(brand_code.strip().upper(), [])
        return [
            MasterlistMatch(source=self.csv_path.name, brd_code=row.get(self._brd_col, ""), row=row)
            for row in rows
        ]

    def lookup_fields(self, row: Dict[str, str]) -> Dict[str, Optional[str]]:
        """Pull price/department/color/item-name out of a matched row, using
        whichever column names were detected for this masterlist."""
        return {
            "price": _format_price(row.get(self._price_col, "")) if self._price_col else None,
            "department": (row.get(self._dept_col) or "").strip() or None if self._dept_col else None,
            "color": (row.get(self._color_col) or "").strip() or None if self._color_col else None,
            "item_name": (row.get(self._item_col) or "").strip() or None if self._item_col else None,
        }

    def loaded_count(self) -> int:
        return sum(len(rows) for rows in self._index.values())


def _format_price(raw: Optional[str]) -> Optional[str]:
    """"850" -> "P850", "850.50" -> "P850.5". Leaves an already-formatted or
    non-numeric value (e.g. "P850") untouched."""
    value = (raw or "").strip()
    if not value:
        return None
    try:
        amount = float(value)
    except ValueError:
        return value
    text = f"{amount:.2f}".rstrip("0").rstrip(".")
    return f"P{text}"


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


def validate_barcode(
    full_line: Optional[str],
    filename: Optional[str],
    masterlist: MasterlistStore,
    *,
    sku_segment_index: int,
    date_code_segment_index: int,
    brand_code_segment_count: int,
    separator: str = "-",
) -> BarcodeValidationResult:
    """Run all checks and return the combined result."""
    brand_code = _leading_segments(full_line, brand_code_segment_count, separator)
    sku_segment = _segment(full_line, sku_segment_index, separator)
    date_code = _segment(full_line, date_code_segment_index, separator)

    brand_matches = masterlist.find_brand_code(brand_code) if brand_code else []
    brand_code_matched = bool(brand_matches)

    fields: Dict[str, Optional[str]] = {"price": None, "department": None, "color": None, "item_name": None}
    if brand_matches:
        fields = masterlist.lookup_fields(brand_matches[0].row)

    fname = (filename or "").upper()
    sku_in_filename = bool(sku_segment) and sku_segment in fname
    date_code_in_filename = bool(date_code) and date_code in fname

    issues: List[str] = []
    if not brand_code:
        issues.append(
            f"Could not determine the brand code (first {brand_code_segment_count} "
            "segments) from the barcode line."
        )
    elif not brand_code_matched:
        issues.append(
            f"Brand code '{brand_code}' was not found in the BRD_CODE column of "
            f"{masterlist.csv_path.name}."
        )
    else:
        field_labels = {
            "price": "Price (UPRICE)",
            "department": "Department (DEP_DESC)",
            "color": "Color (COLOR)",
            "item_name": "Item name (ITEM NAME)",
        }
        for key, label in field_labels.items():
            if not fields.get(key):
                issues.append(
                    f"{label} is missing for brand code '{brand_code}' in "
                    f"{masterlist.csv_path.name}."
                )

    if not sku_segment:
        issues.append(f"Could not read barcode segment {sku_segment_index} (SKU).")
    elif not sku_in_filename:
        issues.append(f"SKU segment '{sku_segment}' was not found in the uploaded filename '{filename}'.")

    if not date_code:
        issues.append(f"Could not read barcode segment {date_code_segment_index} (date code).")
    elif not date_code_in_filename:
        issues.append(f"Date code '{date_code}' was not found in the uploaded filename '{filename}'.")

    all_passed = bool(
        brand_code_matched
        and fields.get("price")
        and fields.get("department")
        and fields.get("color")
        and fields.get("item_name")
        and sku_in_filename
        and date_code_in_filename
    )

    return BarcodeValidationResult(
        brand_code=brand_code,
        brand_code_matched=brand_code_matched,
        brand_code_matches=brand_matches,
        price=fields.get("price"),
        price_found=bool(fields.get("price")),
        department=fields.get("department"),
        department_found=bool(fields.get("department")),
        color=fields.get("color"),
        color_found=bool(fields.get("color")),
        item_name=fields.get("item_name"),
        item_name_found=bool(fields.get("item_name")),
        sku_segment=sku_segment,
        sku_in_filename=sku_in_filename,
        date_code=date_code,
        date_code_in_filename=date_code_in_filename,
        all_checks_passed=all_passed,
        issues=issues,
    )
