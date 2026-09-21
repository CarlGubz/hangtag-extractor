"""Loads the POS masterlist CSV and indexes it by brand-code prefix.

Shared by the multi-page hangtag scan (:mod:`page_validation`), which looks
up a page's BRD_CODE here to locate the masterlist row it's checked against.

``csv_path`` can be a local file path, or an ``http://``/``https://`` URL —
e.g. a Google Sheet's "Publish to web" CSV export link — in which case every
:meth:`reload` re-fetches it, so the reload endpoint (or a restart) always
picks up whatever is currently published rather than a stale local copy.

Call :meth:`MasterlistStore.reload` to pick up changes without restarting
the server.
"""
from __future__ import annotations

import csv
import io
import logging
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from .config import settings
from .schemas import MasterlistMatch

logger = logging.getLogger(__name__)


class MasterlistStore:
    """Loads the POS masterlist CSV and indexes it by brand-code prefix."""

    def __init__(
        self,
        csv_path: str,
        brd_code_columns: List[str],
        brand_code_segment_count: int,
        separator: str = "-",
    ) -> None:
        self.csv_path = str(csv_path)
        self.is_url = self.csv_path.startswith(("http://", "https://"))
        # Shown in status responses and "not found in ..." messages — the
        # bare filename for a local path, the full URL for a remote source
        # (there's no meaningful "filename" to shorten it to).
        self.source_name = self.csv_path if self.is_url else Path(self.csv_path).name
        self.brd_code_columns = brd_code_columns
        self.brand_code_segment_count = brand_code_segment_count
        self.separator = separator

        self._index: Dict[str, List[Dict[str, str]]] = {}
        self._brd_col: Optional[str] = None
        self.reload()

    def _fetch_text(self) -> Optional[str]:
        if self.is_url:
            try:
                with urllib.request.urlopen(self.csv_path, timeout=15) as resp:
                    raw = resp.read()
            except (urllib.error.URLError, OSError) as exc:
                logger.warning("Could not fetch POS masterlist from %s: %s", self.csv_path, exc)
                return None
            return raw.decode("utf-8-sig")

        path = Path(self.csv_path)
        if not path.exists():
            logger.warning("POS masterlist not found: %s", path)
            return None
        return path.read_text(encoding="utf-8-sig")

    def reload(self) -> None:
        index: Dict[str, List[Dict[str, str]]] = {}
        brd_col: Optional[str] = None

        text = self._fetch_text()
        if text is None:
            self._index = {}
            self._brd_col = None
            return

        reader = csv.DictReader(io.StringIO(text))
        fieldnames = reader.fieldnames or []
        brd_col = self._detect_column(fieldnames, self.brd_code_columns)

        if brd_col is None:
            logger.warning("No BRD_CODE-like column found in %s", self.source_name)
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
            len(index), brd_col, self.source_name,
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
            MasterlistMatch(source=self.source_name, brd_code=row.get(self._brd_col, ""), row=row)
            for row in rows
        ]

    def loaded_count(self) -> int:
        return sum(len(rows) for rows in self._index.values())


def select_best_match(
    matches: List[MasterlistMatch], full_brd_code: Optional[str]
) -> Optional[MasterlistMatch]:
    """Pick the right row out of :meth:`MasterlistStore.find_brand_code`'s
    results.

    That lookup indexes the masterlist by only its first
    ``brand_code_segment_count`` segments (default 3, e.g. "U-443-BLK"), which
    is *shorter* than the tag's full BRD_CODE (4 segments, e.g.
    "U-443-BLK-0") — so more than one masterlist row can share that prefix
    whenever the disambiguating value lives in the 4th segment instead of the
    first 3. Apparel tags are exactly this case: the masterlist lists one row
    per SIZE, with the SIZE-SKU digit *as* BRD_CODE's 4th segment (e.g.
    "M-1303-CLT-1" .. "M-1303-CLT-6" for SIZE 1..6), so every SIZE variant of
    one item collapses onto the same "M-1303-CLT" index prefix. Blindly using
    the first match would then validate every SIZE against just one of those
    rows (whichever loaded first) — wrong for every SIZE but that one.

    So: prefer the match whose own full BRD_CODE exactly equals the tag's —
    that's the one row this specific tag actually corresponds to. Only falls
    back to the first indexed match when none matches exactly (e.g. no
    ``full_brd_code`` to compare, or a masterlist column shorter than 4
    segments), same as the pre-existing behaviour.
    """
    if not matches:
        return None
    if full_brd_code:
        target = full_brd_code.strip().upper()
        for m in matches:
            if (m.brd_code or "").strip().upper() == target:
                return m
    return matches[0]


def masterlist_public_fields(row: Dict[str, str]) -> Dict[str, str]:
    """The subset of a masterlist row worth handing to an external AI
    reviewer (see ``ai_review.py``) — just the fields the checker itself
    actually compares against (COLOR / DEP_DESC / UPRICE / ITEM NAME /
    SUP_CODE / SIZE). Deliberately excludes every other column the sheet
    carries — UCOST (internal cost data) included — the AI review only
    needs what's being compared, never the full masterlist row."""
    lowered = {(k or "").strip().lower(): v for k, v in row.items()}

    def pick(*names: str) -> Optional[str]:
        for name in names:
            v = lowered.get(name.strip().lower())
            if v:
                return v.strip()
        return None

    fields = {
        "COLOR": pick(*settings.color_columns),
        "DEP_DESC": pick(*settings.department_columns),
        "SRP": pick(*settings.uprice_columns),
        "ITEM NAME": pick(*settings.item_name_columns),
        "SUP_CODE": pick(*settings.sup_code_columns),
        "SIZE": pick(*settings.size_columns),
    }
    return {k: v for k, v in fields.items() if v}
