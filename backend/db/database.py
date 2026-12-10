import json
import os
from datetime import datetime, timezone

from sqlalchemy import (
    Column, DateTime, Float, Integer, String, Text, case, create_engine, func, inspect, text,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./vc_agent.db")
if DATABASE_URL.startswith("postgres://"):  # Heroku/RDS style URLs
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)

IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
    pool_pre_ping=not IS_SQLITE,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def _utcnow():
    return datetime.now(timezone.utc)


class Deal(Base):
    __tablename__ = "deals"

    id = Column(Integer, primary_key=True, index=True)
    company = Column(String, index=True)
    stage = Column(String)
    final_score = Column(Float)
    verdict = Column(String)
    sector = Column(String, nullable=True)
    scores_json = Column(Text)
    risk_flags_json = Column(Text)
    structured_data_json = Column(Text)
    memo = Column(Text)
    analyzed_at = Column(DateTime(timezone=True), default=_utcnow, index=True)
    # Added with source tracking and claim verification
    research = Column(Text, nullable=True)
    filing_data = Column(Text, nullable=True)
    sec_financials_json = Column(Text, nullable=True)
    sources_json = Column(Text, nullable=True)
    claims_json = Column(Text, nullable=True)
    verification_json = Column(Text, nullable=True)
    similar_deals_json = Column(Text, nullable=True)
    timings_json = Column(Text, nullable=True)
    errors_json = Column(Text, nullable=True)
    duration_seconds = Column(Float, nullable=True)
    supported_pct = Column(Float, nullable=True)


def _add_missing_columns():
    """Tiny forward-only migration: add columns that exist on the model but not in the table.
    Keeps databases created by older versions working without a migration tool."""
    insp = inspect(engine)
    if not insp.has_table(Deal.__tablename__):
        return
    existing = {c["name"] for c in insp.get_columns(Deal.__tablename__)}
    with engine.begin() as conn:
        for col in Deal.__table__.columns:
            if col.name not in existing:
                ddl_type = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE {Deal.__tablename__} ADD COLUMN "{col.name}" {ddl_type}'))


def init_db():
    Base.metadata.create_all(bind=engine)
    _add_missing_columns()


def _dump(v) -> str:
    return json.dumps(v if v is not None else None, default=str)


def save_deal(state: dict) -> Deal:
    db: Session = SessionLocal()
    try:
        structured = state.get("structured_data") or {}
        sector = None
        if isinstance(structured, dict):
            sector = structured.get("sector") or structured.get("industry")
        verification = state.get("verification") or {}
        timings = state.get("timings") or {}

        deal = Deal(
            company=state.get("company"),
            stage=state.get("stage"),
            final_score=state.get("final_score"),
            verdict=state.get("verdict"),
            sector=sector,
            scores_json=_dump(state.get("scores") or {}),
            risk_flags_json=_dump(state.get("risk_flags") or []),
            structured_data_json=_dump(structured),
            memo=state.get("memo"),
            research=state.get("research"),
            filing_data=state.get("filing_data"),
            sec_financials_json=_dump(state.get("sec_financials")),
            sources_json=_dump(state.get("sources") or []),
            claims_json=_dump(state.get("claims") or []),
            verification_json=_dump(verification),
            similar_deals_json=_dump(state.get("similar_deals") or []),
            timings_json=_dump(timings),
            errors_json=_dump(state.get("errors") or []),
            duration_seconds=timings.get("total"),
            supported_pct=verification.get("supported_pct"),
        )
        db.add(deal)
        db.commit()
        db.refresh(deal)
        return deal
    finally:
        db.close()


def get_all_deals() -> list:
    db: Session = SessionLocal()
    try:
        return db.query(Deal).order_by(Deal.analyzed_at.desc()).all()
    finally:
        db.close()


def get_deal_by_id(deal_id: int) -> Deal | None:
    db: Session = SessionLocal()
    try:
        return db.query(Deal).filter(Deal.id == deal_id).first()
    finally:
        db.close()


def get_latest_deal_for(company: str) -> Deal | None:
    db: Session = SessionLocal()
    try:
        return (
            db.query(Deal)
            .filter(func.lower(Deal.company) == company.lower())
            .order_by(Deal.analyzed_at.desc())
            .first()
        )
    finally:
        db.close()


def delete_deal(deal_id: int) -> bool:
    db: Session = SessionLocal()
    try:
        deleted = db.query(Deal).filter(Deal.id == deal_id).delete()
        db.commit()
        return bool(deleted)
    finally:
        db.close()


def get_sector_stats() -> list:
    db: Session = SessionLocal()
    try:
        rows = (
            db.query(
                Deal.sector,
                func.count(Deal.id).label("deal_count"),
                func.avg(Deal.final_score).label("avg_score"),
                func.sum(case((Deal.verdict == "Invest", 1), else_=0)).label("invest_count"),
            )
            .group_by(Deal.sector)
            .all()
        )
        return [
            {
                "sector": row.sector,
                "deal_count": row.deal_count,
                "avg_score": round(float(row.avg_score or 0), 2),
                "invest_rate": round((row.invest_count or 0) / row.deal_count, 2) if row.deal_count else 0.0,
            }
            for row in rows
        ]
    finally:
        db.close()
