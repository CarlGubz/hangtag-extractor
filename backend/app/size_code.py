"""Loads the SIZE reference CSV (``backend/data/reference/SWD-Hangtag-Format-SIZE.csv``)
and converts between a hangtag's printed size label (e.g. "XS") and the POS
masterlist's SIZE-SKU code (e.g. "1").

Reference CSV (auto-detected by header, filename doesn't matter — same
pattern as :mod:`date_code`):

* columns ``SIZE-SKU`` (e.g. "1") / ``SIZE`` (e.g. "XS")

The same map also drives *finding* the SIZE field on an apparel tag page in
the first place (:mod:`apparel_extraction`): rather than assuming SIZE sits
at a fixed line offset — which the bag tag families have already shown
isn't reliable across layouts — a line is recognized as the SIZE field by
matching its content against the known size labels loaded here.

Call :meth:`SizeCodeStore.reload` to pick up file changes without restarting
the server.
"""
from __future__ import annotations

import csv
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


def _detect_column(fieldnames: List[str], candidates: List[str]) -> Optional[str]:
    lowered = {(fn or "").strip().lower(): fn for fn in fieldnames}
    for candidate in candidates:
        if candidate.strip().lower() in lowered:
            return lowered[candidate.strip().lower()]
    return None


class SizeCodeStore:
    """Loads the SIZE-SKU <-> SIZE label reference CSV and recognizes size
    labels wherever they appear in scanned tag text."""

    def __init__(self, reference_dir: Path) -> None:
        self.reference_dir = Path(reference_dir)
        self._sku_by_label: Dict[str, str] = {}   # "XS" -> "1"
        self._label_by_sku: Dict[str, str] = {}   # "1" -> "XS"
        self._token_re: Optional[re.Pattern] = None
        self.reload()

    def reload(self) -> None:
        sku_by_label: Dict[str, str] = {}
        label_by_sku: Dict[str, str] = {}

        for csv_path in sorted(self.reference_dir.glob("*.csv")):
            try:
                with csv_path.open("r", newline="", encoding="utf-8-sig") as f:
                    reader = csv.DictReader(f)
                    fieldnames = reader.fieldnames or []
                    sku_col = _detect_column(fieldnames, ["SIZE-SKU", "SIZE SKU", "SIZESKU"])
                    label_col = _detect_column(fieldnames, ["SIZE"])
                    if not (sku_col and label_col):
                        continue
                    for row in reader:
                        sku = (row.get(sku_col) or "").strip()
                        label = (row.get(label_col) or "").strip().upper()
                        if sku and label:
                            sku_by_label[label] = sku
                            label_by_sku[sku] = label
            except Exception as exc:
                logger.warning("Skipping SIZE reference %s: %s", csv_path.name, exc)

        self._sku_by_label = sku_by_label
        self._label_by_sku = label_by_sku
        # Longest labels first so e.g. "XXL" is matched whole rather than as
        # a substring of a shorter token's search.
        tokens = sorted(sku_by_label.keys(), key=len, reverse=True)
        self._token_re = (
            re.compile(
                r"(?<![A-Za-z0-9])(" + "|".join(re.escape(t) for t in tokens) + r")(?![A-Za-z0-9])",
                re.IGNORECASE,
            )
            if tokens
            else None
        )
        logger.info("Loaded %d SIZE-SKU entries from %s", len(sku_by_label), self.reference_dir)

    def is_size_label(self, text: Optional[str]) -> bool:
        """True if ``text`` (trimmed) is, in its entirety, a known size
        label — used to recognize a line that's *only* the SIZE field."""
        return bool(text) and text.strip().upper() in self._sku_by_label

    def find_label(self, text: Optional[str]) -> Optional[str]:
        """Find a standalone known size label anywhere inside ``text`` (word
        -boundary match, so e.g. "S" doesn't match inside "Stuart"). Used as
        a fallback when SIZE doesn't have a line entirely to itself."""
        if not text or not self._token_re:
            return None
        m = self._token_re.search(text)
        return m.group(1).upper() if m else None

    def to_sku(self, label: Optional[str]) -> Optional[str]:
        if not label:
            return None
        return self._sku_by_label.get(label.strip().upper())

    def to_label(self, sku: Optional[str]) -> Optional[str]:
        if not sku:
            return None
        return self._label_by_sku.get(sku.strip())

    def loaded(self) -> bool:
        return bool(self._sku_by_label)
