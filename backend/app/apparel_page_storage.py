"""Persistence for scanned apparel hangtag pages
(:class:`~.schemas.ApparelPageRow` + :class:`~.schemas.ApparelPageValidationResult`).

Same shape as :mod:`page_storage` (the bag flow's CSV backend), in its own
file (``backend/data/apparel_page_extractions.csv``) so the two tag families'
histories never mix. First six columns are exactly the requested apparel
shape (``DEP_DESC | SRP | ITEM NAME | SIZE | COLOR | BRD_CODE``); the
remaining columns carry traceability (source file, page number, validation
outcome).
"""
from __future__ import annotations

import csv
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from .schemas import ApparelPageRow, ApparelPageValidationResult

logger = logging.getLogger(__name__)

CSV_FIELDS = [
    "DEP_DESC",
    "SRP",
    "ITEM NAME",
    "SIZE",
    "COLOR",
    "BRD_CODE",
    "SUP_CODE",
    "id",
    "source_filename",
    "page_number",
    "full_line",
    "sku_segment",
    "brand_code_matched",
    "color_match",
    "dep_desc_match",
    "srp_match",
    "item_name_match",
    "size_match",
    "sup_code_match",
    "filename_date_code",
    "filename_date_code_match",
    "all_checks_passed",
    "issues",
    "reasoning",
    "extracted_at",
]


class ApparelPageRowRepository:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with self.path.open("w", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=CSV_FIELDS).writeheader()
        else:
            self._migrate_header_if_needed()

    def _migrate_header_if_needed(self) -> None:
        with self.path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames == CSV_FIELDS:
                return
            rows = list(reader)

        tmp_path = self.path.with_name(self.path.name + ".migrating.tmp")
        with tmp_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
            for row in rows:
                writer.writerow({field: row.get(field, "") or "" for field in CSV_FIELDS})

        attempts = 5
        for attempt in range(1, attempts + 1):
            try:
                os.replace(tmp_path, self.path)
                return
            except PermissionError:
                if attempt == attempts:
                    tmp_path.unlink(missing_ok=True)
                    logger.warning(
                        "Could not update the schema of %s — it's locked by another "
                        "process. Skipping the migration for now; it will retry on "
                        "the next restart.",
                        self.path,
                    )
                    return
                time.sleep(0.3 * attempt)

    def add(self, row: ApparelPageRow, validation: ApparelPageValidationResult, source_filename: str) -> None:
        with self._lock:
            with self.path.open("a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(
                    self._to_row(row, validation, source_filename)
                )

    def list(self) -> List[dict]:
        with self._lock:
            if not self.path.exists():
                return []
            with self.path.open("r", newline="", encoding="utf-8") as f:
                return list(csv.DictReader(f))

    @staticmethod
    def _to_row(row: ApparelPageRow, validation: ApparelPageValidationResult, source_filename: str) -> dict:
        return {
            "DEP_DESC": row.dep_desc or "",
            "SRP": row.srp or "",
            "ITEM NAME": row.item_name or "",
            "SIZE": row.size or "",
            "COLOR": row.color or "",
            "BRD_CODE": row.brd_code or "",
            "SUP_CODE": row.sup_code or "",
            "id": str(uuid.uuid4()),
            "source_filename": source_filename,
            "page_number": row.page_number,
            "full_line": row.full_line or "",
            "sku_segment": row.sku_segment or "",
            "brand_code_matched": validation.brand_code_matched,
            "color_match": validation.color_match,
            "dep_desc_match": validation.dep_desc_match,
            "srp_match": validation.srp_match,
            "item_name_match": validation.item_name_match,
            "size_match": validation.size_match,
            "sup_code_match": validation.sup_code_match,
            "filename_date_code": validation.filename_date_code or "",
            "filename_date_code_match": validation.filename_date_code_match,
            "all_checks_passed": validation.all_checks_passed,
            "issues": "|".join(validation.issues),
            "reasoning": validation.reasoning or "",
            "extracted_at": datetime.now(timezone.utc).isoformat(),
        }
