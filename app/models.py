import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey,
    Integer, JSON, Numeric, String, Text
)

from database import Base


def _uuid():
    return str(uuid.uuid4())


class Job(Base):
    __tablename__ = "jobs"

    id = Column(String, primary_key=True, default=_uuid)
    filename = Column(String, nullable=False)
    status = Column(String, default="pending", nullable=False)
    row_count_raw = Column(Integer, nullable=True)
    row_count_clean = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(String, primary_key=True, default=_uuid)
    job_id = Column(String, ForeignKey("jobs.id"), nullable=False)
    txn_id = Column(String, nullable=True)
    date = Column(Date, nullable=True)
    merchant = Column(String, nullable=True)
    amount = Column(Numeric(15, 2), nullable=True)
    currency = Column(String(10), nullable=True)
    status = Column(String(20), nullable=True)
    category = Column(String(50), nullable=True)
    account_id = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    is_anomaly = Column(Boolean, default=False, nullable=False)
    anomaly_reason = Column(Text, nullable=True)
    llm_category = Column(String(50), nullable=True)
    llm_raw_response = Column(Text, nullable=True)
    llm_failed = Column(Boolean, default=False, nullable=False)


class JobSummary(Base):
    __tablename__ = "job_summaries"

    id = Column(String, primary_key=True, default=_uuid)
    job_id = Column(String, ForeignKey("jobs.id"), unique=True, nullable=False)
    total_spend_inr = Column(Numeric(15, 2), nullable=True)
    total_spend_usd = Column(Numeric(15, 2), nullable=True)
    top_merchants = Column(JSON, nullable=True)
    anomaly_count = Column(Integer, default=0, nullable=False)
    narrative = Column(Text, nullable=True)
    risk_level = Column(String(10), nullable=True)
    category_breakdown = Column(JSON, nullable=True)
