"""Persistence for extracted SKUs.

``SkuRepository`` is the interface the API depends on. Today it is backed by a
CSV file (``CsvSkuRepository``). To move to PostgreSQL later, implement the same
three methods with SQLAlchemy (see ``postgres_repository.py`` for a ready
template) and swap the instance created in ``main.py`` — no other code changes.
"""
from __future__ import annotations

import csv
import logging
import os
import threading
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from .schemas import SkuRecord

logger = logging.getLogger(__name__)

CSV_FIELDS = [
    "id",
    "sku",
    "full_line",
    "source_filename",
    "method",
    "confidence",
    "match_status",
    "matched_sources",
    "brand_code",
    "validation_status",
    "validation_issues",
    "extracted_at",
]


class SkuRepository(ABC):
    @abstractmethod
    def add(self, record: SkuRecord) -> SkuRecord: ...

    @abstractmethod
    def list(self) -> List[SkuRecord]: ...

    @abstractmethod
    def find_by_sku(self, sku: str) -> Optional[SkuRecord]: ...


class CsvSkuRepository(SkuRepository):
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
        """Rewrite the file with the current CSV_FIELDS if an older schema
        (e.g. before the validation columns existed) is on disk, so appends
        below stay aligned with the header row.

        Writes to a temp file and swaps it in with ``os.replace`` (a single
        atomic rename) rather than truncating the original in place, and
        retries briefly — on Windows the file can be transiently locked by a
        cloud-sync client (OneDrive), antivirus scanner, or an editor with it
        open. If it's still locked after that, the migration is skipped for
        now (logged, not fatal) and retried the next time the app starts.
        """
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
                        "process (commonly OneDrive/cloud sync, antivirus, or an "
                        "editor with the file open). Skipping the migration for now; "
                        "it will retry on the next restart. New extractions will still "
                        "be recorded, but their validation columns may not show up "
                        "under the right header until the file is migrated.",
                        self.path,
                    )
                    return
                time.sleep(0.3 * attempt)

    def add(self, record: SkuRecord) -> SkuRecord:
        with self._lock:
            record.id = record.id or str(uuid.uuid4())
            record.extracted_at = record.extracted_at or datetime.now(timezone.utc).isoformat()
            with self.path.open("a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(self._to_row(record))
        return record

    def list(self) -> List[SkuRecord]:
        with self._lock:
            if not self.path.exists():
                return []
            with self.path.open("r", newline="", encoding="utf-8") as f:
                return [self._from_row(row) for row in csv.DictReader(f)]

    def find_by_sku(self, sku: str) -> Optional[SkuRecord]:
        target = (sku or "").strip().upper()
        for record in self.list():
            if (record.sku or "").upper() == target:
                return record
        return None

    # --- row <-> model -----------------------------------------------------
    @staticmethod
    def _to_row(r: SkuRecord) -> dict:
        return {
            "id": r.id or "",
            "sku": r.sku or "",
            "full_line": r.full_line or "",
            "source_filename": r.source_filename or "",
            "method": r.method,
            "confidence": "" if r.confidence is None else r.confidence,
            "match_status": r.match_status,
            "matched_sources": ";".join(r.matched_sources),
            "brand_code": r.brand_code or "",
            "validation_status": r.validation_status,
            "validation_issues": "|".join(r.validation_issues),
            "extracted_at": r.extracted_at or "",
        }

    @staticmethod
    def _from_row(row: dict) -> SkuRecord:
        conf = row.get("confidence") or ""
        sources = row.get("matched_sources") or ""
        issues = row.get("validation_issues") or ""
        return SkuRecord(
            id=row.get("id") or None,
            sku=row.get("sku") or None,
            full_line=row.get("full_line") or None,
            source_filename=row.get("source_filename") or None,
            method=row.get("method") or "none",
            confidence=float(conf) if conf else None,
            match_status=row.get("match_status") or "unmatched",
            matched_sources=[s for s in sources.split(";") if s],
            brand_code=row.get("brand_code") or None,
            validation_status=row.get("validation_status") or "not_checked",
            validation_issues=[s for s in issues.split("|") if s],
            extracted_at=row.get("extracted_at") or None,
        )
