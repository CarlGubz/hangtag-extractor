"""Loads the POS masterlist CSV and indexes it by brand-code prefix.

Shared by the multi-page hangtag scan (:mod:`page_validation`), which looks
up a page's BRD_CODE here to locate the masterlist row it's checked against.

Call :meth:`MasterlistStore.reload` to pick up file changes without
restarting the server.
"""
from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Dict, List, Optional

from .schemas import MasterlistMatch

logger = logging.getLogger(__name__)


class MasterlistStore:
    """Loads the POS masterlist CSV and indexes it by brand-code prefix."""

    def __init__(
        self,
        csv_path: Path,
        brd_code_columns: List[str],
        brand_code_segment_count: int,
        separator: str = "-",
    ) -> None:
        self.csv_path = Path(csv_path)
        self.brd_code_columns = brd_code_columns
        self.brand_code_segment_count = brand_code_segment_count
        self.separator = separator

        self._index: Dict[str, List[Dict[str, str]]] = {}
        self._brd_col: Optional[str] = None
        self.reload()

    def reload(self) -> None:
        index: Dict[str, List[Dict[str, str]]] = {}
        brd_col: Optional[str] = None
        if not self.csv_path.exists():
            logger.warning("POS masterlist not found: %s", self.csv_path)
            self._index = {}
            self._brd_col = None
            return

        with self.csv_path.open("r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            brd_col = self._detect_column(fieldnames, self.brd_code_columns)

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

    def loaded_count(self) -> int:
        return sum(len(rows) for rows in self._index.values())
