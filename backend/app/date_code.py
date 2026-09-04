"""Convert a hangtag filename's quarter/month/year tokens into the SKU
date-code segment, using the CSVs in ``backend/data/reference`` as the
lookup tables.

Filenames follow the convention ``Q4_Dec_2026_...`` (quarter, month, year —
see ``README.md``). The barcode's SKU segment encodes the same period as
``040L2600``: ``04`` (QuarterSKU for Q4) + ``0L`` (POMonth for Dec) + ``2600``
(YearSKU for 2026). This module extracts the three tokens from the filename
and looks each one up in its reference CSV to build the same code, so it can
be compared against the barcode's SKU segment even though the filename never
spells out "040L2600" literally.

Reference CSVs (auto-detected by header, filename doesn't matter):

* Quarter — columns ``Quarter`` / ``QuarterNum`` (e.g. "Q4") / ``QuarterSKU``
  (e.g. "04")
* Month — columns ``Month`` (e.g. "Dec") / ``POMonth`` (e.g. "0L")
* Year — columns ``Year`` (e.g. "2026") / ``YearSKU`` (e.g. "2600")

Call :meth:`DateCodeStore.reload` to pick up file changes without restarting
the server.
"""
from __future__ import annotations

import csv
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Plain `\b` doesn't help here — filenames separate tokens with "_", and "_"
# counts as a word character, so e.g. "Q4_Dec" has no \b between "4" and "_".
# Use explicit alphanumeric lookaround instead so "_"/"-"/" " all count as
# separators.
_NOT_ALNUM = r"(?<![A-Za-z0-9])"
_NOT_ALNUM_AHEAD = r"(?![A-Za-z0-9])"
_QUARTER_RE = re.compile(rf"{_NOT_ALNUM}Q([1-4]){_NOT_ALNUM_AHEAD}", re.IGNORECASE)
_YEAR_RE = re.compile(rf"{_NOT_ALNUM}(19\d{{2}}|20\d{{2}}){_NOT_ALNUM_AHEAD}")
_MONTH_RE = re.compile(
    rf"{_NOT_ALNUM}(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?"
    rf"|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?){_NOT_ALNUM_AHEAD}",
    re.IGNORECASE,
)


def _detect_column(fieldnames: List[str], candidates: List[str]) -> Optional[str]:
    lowered = {(fn or "").strip().lower(): fn for fn in fieldnames}
    for candidate in candidates:
        if candidate.strip().lower() in lowered:
            return lowered[candidate.strip().lower()]
    return None


class DateCodeStore:
    """Loads the quarter/month/year reference CSVs and converts filename
    date tokens (e.g. "Q4", "Dec", "2026") into the SKU date-code segment
    (e.g. "040L2600")."""

    def __init__(self, reference_dir: Path) -> None:
        self.reference_dir = Path(reference_dir)
        self._quarter_map: Dict[str, str] = {}
        self._month_map: Dict[str, str] = {}
        self._year_map: Dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        quarter_map: Dict[str, str] = {}
        month_map: Dict[str, str] = {}
        year_map: Dict[str, str] = {}

        for csv_path in sorted(self.reference_dir.glob("*.csv")):
            try:
                with csv_path.open("r", newline="", encoding="utf-8-sig") as f:
                    reader = csv.DictReader(f)
                    fieldnames = reader.fieldnames or []
                    quarter_num_col = _detect_column(fieldnames, ["QuarterNum"])
                    quarter_sku_col = _detect_column(fieldnames, ["QuarterSKU"])
                    quarter_col = _detect_column(fieldnames, ["Quarter"])
                    month_col = _detect_column(fieldnames, ["Month"])
                    pomonth_col = _detect_column(fieldnames, ["POMonth"])
                    year_col = _detect_column(fieldnames, ["Year"])
                    year_sku_col = _detect_column(fieldnames, ["YearSKU"])

                    if quarter_num_col and quarter_sku_col:
                        for row in reader:
                            num = (row.get(quarter_num_col) or "").strip().upper()
                            sku = (row.get(quarter_sku_col) or "").strip()
                            plain = (row.get(quarter_col) or "").strip() if quarter_col else ""
                            if not (num and sku):
                                continue
                            quarter_map[num] = sku                    # "Q4" -> "04"
                            quarter_map[num.lstrip("Q")] = sku         # "4"  -> "04"
                            if plain:
                                quarter_map[plain.upper()] = sku       # "4"  -> "04"
                    elif month_col and pomonth_col:
                        for row in reader:
                            name = (row.get(month_col) or "").strip().upper()
                            code = (row.get(pomonth_col) or "").strip()
                            if name and code:
                                month_map[name[:3]] = code             # "DEC" -> "0L"
                    elif year_col and year_sku_col:
                        for row in reader:
                            year = (row.get(year_col) or "").strip()
                            sku = (row.get(year_sku_col) or "").strip()
                            if year and sku:
                                year_map[year] = sku                   # "2026" -> "2600"
            except Exception as exc:
                logger.warning("Skipping date-code reference %s: %s", csv_path.name, exc)

        self._quarter_map = quarter_map
        self._month_map = month_map
        self._year_map = year_map
        logger.info(
            "Loaded date-code reference: %d quarter, %d month, %d year entries from %s",
            len(quarter_map), len(month_map), len(year_map), self.reference_dir,
        )

    def extract_tokens(self, filename: Optional[str]) -> Optional[tuple[str, str, str]]:
        """Pull the quarter/month/year tokens out of a filename, e.g.
        "Q4_Dec_2026_DVL Mini Clutch Sling_Suntaya.pdf" -> ("Q4", "DEC", "2026").
        Returns None if any of the three is missing."""
        if not filename:
            return None
        qm = _QUARTER_RE.search(filename)
        mm = _MONTH_RE.search(filename)
        ym = _YEAR_RE.search(filename)
        if not (qm and mm and ym):
            return None
        return f"Q{qm.group(1)}", mm.group(1)[:3].upper(), ym.group(1)

    def convert(self, quarter: str, month: str, year: str) -> Optional[str]:
        """("Q4", "DEC", "2026") -> "040L2600", or None if any token isn't in
        the reference CSVs."""
        qsku = self._quarter_map.get(quarter.strip().upper())
        msku = self._month_map.get(month.strip().upper()[:3])
        ysku = self._year_map.get(year.strip())
        if not (qsku and msku and ysku):
            return None
        return f"{qsku}{msku}{ysku}"

    def code_from_filename(self, filename: Optional[str]) -> Optional[str]:
        """"Q4_Dec_2026_....pdf" -> "040L2600", or None if the tokens can't
        be found in the filename or aren't in the reference CSVs."""
        tokens = self.extract_tokens(filename)
        if not tokens:
            return None
        return self.convert(*tokens)

    def loaded(self) -> bool:
        return bool(self._quarter_map and self._month_map and self._year_map)
