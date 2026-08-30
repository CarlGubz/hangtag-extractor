"""Compare extracted SKUs against reference data sources (CSV files).

Every ``*.csv`` in ``settings.reference_dir`` is treated as a data source. The
SKU column is auto-detected from ``settings.reference_sku_columns`` (falling back
to the first column). Call :meth:`ReferenceStore.reload` to pick up file changes
without restarting the server.
"""
from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Dict, List, Optional

from .schemas import ComparisonResult, ReferenceMatch

logger = logging.getLogger(__name__)


class ReferenceStore:
    def __init__(self, reference_dir: Path, sku_column_candidates: List[str]) -> None:
        self.reference_dir = Path(reference_dir)
        self.sku_column_candidates = sku_column_candidates
        self._index: Dict[str, List[ReferenceMatch]] = {}
        self.reload()

    def reload(self) -> None:
        index: Dict[str, List[ReferenceMatch]] = {}
        self.reference_dir.mkdir(parents=True, exist_ok=True)
        for csv_path in sorted(self.reference_dir.glob("*.csv")):
            try:
                self._index_file(csv_path, index)
            except Exception as exc:
                logger.warning("Skipping reference %s: %s", csv_path.name, exc)
        self._index = index
        logger.info("Loaded %d reference SKUs from %d source(s).",
                    len(index), len(self.sources()))

    def _index_file(self, csv_path: Path, index: Dict[str, List[ReferenceMatch]]) -> None:
        with csv_path.open("r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            sku_col = self._detect_sku_column(reader.fieldnames or [])
            if sku_col is None:
                logger.warning("No usable columns in %s", csv_path.name)
                return
            for row in reader:
                sku = (row.get(sku_col) or "").strip().upper()
                if not sku:
                    continue
                index.setdefault(sku, []).append(
                    ReferenceMatch(source=csv_path.name, sku=sku,
                                   row={k: (v or "") for k, v in row.items()})
                )

    def _detect_sku_column(self, fieldnames: List[str]) -> Optional[str]:
        lowered = {fn.lower(): fn for fn in fieldnames}
        for candidate in self.sku_column_candidates:
            if candidate.lower() in lowered:
                return lowered[candidate.lower()]
        return fieldnames[0] if fieldnames else None

    def compare(self, sku: Optional[str]) -> ComparisonResult:
        sources = self.sources()
        if not sku:
            return ComparisonResult(sku=sku, matched=False, matches=[], sources_checked=sources)
        matches = self._index.get(sku.strip().upper(), [])
        return ComparisonResult(
            sku=sku,
            matched=bool(matches),
            matches=matches,
            sources_checked=sources,
        )

    def sources(self) -> List[str]:
        return sorted(p.name for p in self.reference_dir.glob("*.csv"))
