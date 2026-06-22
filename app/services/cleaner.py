import re
import uuid
from typing import Tuple

import pandas as pd
from dateutil import parser as dateutil_parser


def _parse_date(val):
    if pd.isna(val) or str(val).strip() == "":
        return None
    try:
        return dateutil_parser.parse(str(val), dayfirst=False).date()
    except Exception:
        try:
            return dateutil_parser.parse(str(val), dayfirst=True).date()
        except Exception:
            return None


def _parse_amount(val):
    if pd.isna(val):
        return None
    s = str(val).strip()
    s = s.lstrip("$").replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _normalize_currency(val):
    if pd.isna(val):
        return None
    s = str(val).strip().upper()
    if s in ("INR", "USD"):
        return s
    return None


def _normalize_status(val):
    if pd.isna(val):
        return None
    s = str(val).strip().upper()
    if s in ("SUCCESS", "FAILED", "PENDING"):
        return s
    return None


def clean_dataframe(df: pd.DataFrame) -> Tuple[pd.DataFrame, int, int]:
    raw_count = len(df)

    # Step 1 — remove exact duplicate rows
    df = df.drop_duplicates()

    # Step 2 — normalize dates
    if "date" in df.columns:
        df["date"] = df["date"].apply(_parse_date)

    # Step 3 — clean amounts
    if "amount" in df.columns:
        df["amount"] = df["amount"].apply(_parse_amount)

    # Step 4 — normalize currency
    if "currency" in df.columns:
        df["currency"] = df["currency"].apply(_normalize_currency)

    # Step 5 — normalize status
    if "status" in df.columns:
        df["status"] = df["status"].apply(_normalize_status)

    # Step 6 — fill missing category
    if "category" in df.columns:
        df["category"] = df["category"].apply(
            lambda v: "Uncategorised" if (pd.isna(v) or str(v).strip() == "") else v
        )
    else:
        df["category"] = "Uncategorised"

    # Step 7 — generate txn_id for rows with blank txn_id
    if "txn_id" in df.columns:
        df["txn_id"] = df["txn_id"].apply(
            lambda v: str(uuid.uuid4()) if (pd.isna(v) or str(v).strip() == "") else v
        )
    else:
        df["txn_id"] = [str(uuid.uuid4()) for _ in range(len(df))]

    clean_count = len(df)
    return df, raw_count, clean_count
