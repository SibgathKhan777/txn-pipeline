import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy.orm import Session

from database import get_db
from models import Job, JobSummary, Transaction
from schemas import (
    JobCreateResponse,
    JobListItem,
    JobResultsResponse,
    JobStatusResponse,
    TransactionOut,
)
from worker.tasks import process_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/upload", response_model=JobCreateResponse, status_code=status.HTTP_201_CREATED)
async def upload_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are accepted.",
        )

    csv_bytes = await file.read()
    csv_string = csv_bytes.decode("utf-8")

    job = Job(
        id=str(uuid.uuid4()),
        filename=file.filename,
        status="pending",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    process_job.delay(str(job.id), csv_string)

    return JobCreateResponse(
        job_id=job.id,
        status=job.status,
        message="Job submitted successfully. Processing started.",
    )


@router.get("/{job_id}/status", response_model=JobStatusResponse)
def get_job_status(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    summary_dict = None
    if job.status == "completed":
        summary = db.query(JobSummary).filter(JobSummary.job_id == job_id).first()
        if summary:
            summary_dict = {
                "total_spend_inr": float(summary.total_spend_inr) if summary.total_spend_inr else 0,
                "total_spend_usd": float(summary.total_spend_usd) if summary.total_spend_usd else 0,
                "top_merchants": summary.top_merchants,
                "anomaly_count": summary.anomaly_count,
                "narrative": summary.narrative,
                "risk_level": summary.risk_level,
                "category_breakdown": summary.category_breakdown,
            }

    return JobStatusResponse(
        job_id=job.id,
        status=job.status,
        filename=job.filename,
        created_at=job.created_at,
        completed_at=job.completed_at,
        summary=summary_dict,
    )


@router.get("/{job_id}/results", response_model=JobResultsResponse)
def get_job_results(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    if job.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Job not completed yet",
        )

    transactions = db.query(Transaction).filter(Transaction.job_id == job_id).all()
    anomalies = [t for t in transactions if t.is_anomaly]

    category_breakdown: dict = {}
    for txn in transactions:
        cat = txn.category or "Uncategorised"
        amt = float(txn.amount) if txn.amount is not None else 0.0
        category_breakdown[cat] = category_breakdown.get(cat, 0.0) + amt

    summary = db.query(JobSummary).filter(JobSummary.job_id == job_id).first()
    summary_dict = None
    if summary:
        summary_dict = {
            "total_spend_inr": float(summary.total_spend_inr) if summary.total_spend_inr else 0,
            "total_spend_usd": float(summary.total_spend_usd) if summary.total_spend_usd else 0,
            "top_merchants": summary.top_merchants,
            "anomaly_count": summary.anomaly_count,
            "narrative": summary.narrative,
            "risk_level": summary.risk_level,
            "category_breakdown": summary.category_breakdown,
        }

    txn_out = [TransactionOut.model_validate(t) for t in transactions]
    anomaly_out = [TransactionOut.model_validate(t) for t in anomalies]

    return JobResultsResponse(
        job_id=job.id,
        status=job.status,
        transactions=txn_out,
        anomalies=anomaly_out,
        category_breakdown=category_breakdown,
        summary=summary_dict,
    )


@router.get("", response_model=List[JobListItem])
def list_jobs(status: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(Job)
    if status:
        query = query.filter(Job.status == status)
    jobs = query.order_by(Job.created_at.desc()).all()

    return [
        JobListItem(
            job_id=j.id,
            filename=j.filename,
            status=j.status,
            row_count_raw=j.row_count_raw,
            created_at=j.created_at,
        )
        for j in jobs
    ]
