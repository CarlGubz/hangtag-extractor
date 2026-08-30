"""Drop-in PostgreSQL implementation of ``SkuRepository`` (template).

Not imported by default. To switch storage from CSV to PostgreSQL:

1. ``pip install sqlalchemy psycopg2-binary``
2. Set ``DATABASE_URL`` (e.g. ``postgresql+psycopg2://user:pass@localhost/hangtags``).
3. In ``main.py`` replace::

       repository = CsvSkuRepository(settings.extracted_csv)

   with::

       from .postgres_repository import PostgresSkuRepository
       repository = PostgresSkuRepository(os.environ["DATABASE_URL"])

Because it implements the same three methods, nothing else changes.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from .schemas import SkuRecord
from .storage import SkuRepository

try:
    from sqlalchemy import (
        Column,
        DateTime,
        Float,
        String,
        create_engine,
        select,
    )
    from sqlalchemy.orm import DeclarativeBase, Session
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "PostgresSkuRepository needs SQLAlchemy: pip install sqlalchemy psycopg2-binary"
    ) from exc


class Base(DeclarativeBase):
    pass


class SkuRow(Base):
    __tablename__ = "extracted_skus"

    id = Column(String, primary_key=True)
    sku = Column(String, index=True)
    full_line = Column(String)
    source_filename = Column(String)
    method = Column(String)
    confidence = Column(Float, nullable=True)
    match_status = Column(String)
    matched_sources = Column(String)  # ';'-joined
    brand_code = Column(String, nullable=True)
    validation_status = Column(String, default="not_checked")
    validation_issues = Column(String)  # '|'-joined
    extracted_at = Column(DateTime(timezone=True))


class PostgresSkuRepository(SkuRepository):
    def __init__(self, database_url: str) -> None:
        self.engine = create_engine(database_url, future=True)
        Base.metadata.create_all(self.engine)

    def add(self, record: SkuRecord) -> SkuRecord:
        import uuid

        record.id = record.id or str(uuid.uuid4())
        record.extracted_at = record.extracted_at or datetime.now(timezone.utc).isoformat()
        with Session(self.engine) as session:
            session.add(
                SkuRow(
                    id=record.id,
                    sku=record.sku,
                    full_line=record.full_line,
                    source_filename=record.source_filename,
                    method=record.method,
                    confidence=record.confidence,
                    match_status=record.match_status,
                    matched_sources=";".join(record.matched_sources),
                    brand_code=record.brand_code,
                    validation_status=record.validation_status,
                    validation_issues="|".join(record.validation_issues),
                    extracted_at=datetime.fromisoformat(record.extracted_at),
                )
            )
            session.commit()
        return record

    def list(self) -> List[SkuRecord]:
        with Session(self.engine) as session:
            rows = session.scalars(select(SkuRow)).all()
            return [self._to_model(r) for r in rows]

    def find_by_sku(self, sku: str) -> Optional[SkuRecord]:
        with Session(self.engine) as session:
            row = session.scalars(
                select(SkuRow).where(SkuRow.sku == (sku or "").strip().upper())
            ).first()
            return self._to_model(row) if row else None

    @staticmethod
    def _to_model(r: "SkuRow") -> SkuRecord:
        return SkuRecord(
            id=r.id,
            sku=r.sku,
            full_line=r.full_line,
            source_filename=r.source_filename,
            method=r.method,
            confidence=r.confidence,
            match_status=r.match_status,
            matched_sources=[s for s in (r.matched_sources or "").split(";") if s],
            brand_code=r.brand_code,
            validation_status=r.validation_status or "not_checked",
            validation_issues=[s for s in (r.validation_issues or "").split("|") if s],
            extracted_at=r.extracted_at.isoformat() if r.extracted_at else None,
        )
