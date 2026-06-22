import io
import os
import sys
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from database import SessionLocal
from models import Job, JobSummary, Transaction
from services.anomaly import detect_anomalies
from services.cleaner import clean_dataframe
from services.llm_service import classify_transactions_batch, generate_narrative_summary
from worker.celery_app import celery_app


@celery_app.task(name="process_job")
def process_job(job_id: str, csv_string: str):
    session = SessionLocal()
    job = None

    try:
        # STEP 0 — Setup
        job = session.query(Job).filter(Job.id == job_id).first()
        if not job:
            raise ValueError(f"Job {job_id} not found in database.")
        job.status = "processing"
        session.commit()

        # STEP 1 — Parse CSV
        df = pd.read_csv(io.StringIO(csv_string))
        raw_count = len(df)

        # STEP 2 — Clean Data
        cleaned_df, raw_count, clean_count = clean_dataframe(df)

        # STEP 3 — Anomaly Detection
        annotated_df = detect_anomalies(cleaned_df)

        # STEP 4 — LLM Classification
        uncategorised_mask = annotated_df["category"] == "Uncategorised"
        uncategorised_rows = annotated_df[uncategorised_mask].copy()

        if not uncategorised_rows.empty:
            txn_list_for_llm = []
            for _, row in uncategorised_rows.iterrows():
                txn_list_for_llm.append(
                    {
                        "txn_id": str(row.get("txn_id", "")),
                        "merchant": str(row.get("merchant", "")) if pd.notna(row.get("merchant")) else "",
                        "amount": float(row.get("amount")) if pd.notna(row.get("amount")) else None,
                        "currency": str(row.get("currency", "")) if pd.notna(row.get("currency")) else "",
                        "notes": str(row.get("notes", "")) if pd.notna(row.get("notes")) else "",
                    }
                )

            classified = classify_transactions_batch(txn_list_for_llm)
            classified_map = {t["txn_id"]: t for t in classified}

            for idx in uncategorised_rows.index:
                txn_id = str(annotated_df.at[idx, "txn_id"])
                if txn_id in classified_map:
                    result = classified_map[txn_id]
                    annotated_df.at[idx, "llm_category"] = result.get("llm_category", "Uncategorised")
                    annotated_df.at[idx, "llm_raw_response"] = result.get("llm_raw_response", "")
                    annotated_df.at[idx, "llm_failed"] = result.get("llm_failed", False)

        # STEP 5 — Persist Transactions
        transaction_objects = []
        for _, row in annotated_df.iterrows():
            txn = Transaction(
                id=str(uuid.uuid4()),
                job_id=job_id,
                txn_id=str(row["txn_id"]) if pd.notna(row.get("txn_id")) else None,
                date=row["date"] if pd.notna(row.get("date")) else None,
                merchant=str(row["merchant"]) if pd.notna(row.get("merchant")) else None,
                amount=float(row["amount"]) if pd.notna(row.get("amount")) else None,
                currency=str(row["currency"]) if pd.notna(row.get("currency")) else None,
                status=str(row["status"]) if pd.notna(row.get("status")) else None,
                category=str(row["category"]) if pd.notna(row.get("category")) else "Uncategorised",
                account_id=str(row["account_id"]) if pd.notna(row.get("account_id")) else None,
                notes=str(row["notes"]) if pd.notna(row.get("notes")) else None,
                is_anomaly=bool(row.get("is_anomaly", False)),
                anomaly_reason=str(row["anomaly_reason"]) if row.get("anomaly_reason") else None,
                llm_category=str(row["llm_category"]) if pd.notna(row.get("llm_category")) else None,
                llm_raw_response=str(row["llm_raw_response"]) if pd.notna(row.get("llm_raw_response")) else None,
                llm_failed=bool(row.get("llm_failed", False)),
            )
            transaction_objects.append(txn)

        session.bulk_save_objects(transaction_objects)
        session.commit()

        # STEP 6 — LLM Narrative Summary
        txn_dicts = []
        for _, row in annotated_df.iterrows():
            txn_dicts.append(
                {
                    "txn_id": str(row.get("txn_id", "")),
                    "merchant": str(row.get("merchant", "")) if pd.notna(row.get("merchant")) else "",
                    "amount": float(row["amount"]) if pd.notna(row.get("amount")) else None,
                    "currency": str(row.get("currency", "")) if pd.notna(row.get("currency")) else "",
                    "category": str(row.get("category", "Uncategorised")),
                }
            )

        anomaly_count = int(annotated_df["is_anomaly"].sum())
        summary_data = generate_narrative_summary(txn_dicts, anomaly_count)

        # Category breakdown
        cat_series = annotated_df.groupby("category")["amount"].sum()
        category_breakdown = {k: (float(v) if pd.notna(v) else 0.0) for k, v in cat_series.items()}

        job_summary = JobSummary(
            id=str(uuid.uuid4()),
            job_id=job_id,
            total_spend_inr=float(summary_data.get("total_spend_inr", 0) or 0),
            total_spend_usd=float(summary_data.get("total_spend_usd", 0) or 0),
            top_merchants=summary_data.get("top_merchants", []),
            anomaly_count=anomaly_count,
            narrative=summary_data.get("narrative", ""),
            risk_level=summary_data.get("risk_level", "unknown"),
            category_breakdown=category_breakdown,
        )
        session.add(job_summary)
        session.commit()

        # STEP 7 — Finalize
        job.status = "completed"
        job.completed_at = datetime.utcnow()
        job.row_count_raw = raw_count
        job.row_count_clean = clean_count
        session.commit()

    except Exception as exc:
        if job is not None:
            try:
                job.status = "failed"
                job.error_message = str(exc)
                session.commit()
            except Exception:
                session.rollback()
        raise

    finally:
        session.close()
