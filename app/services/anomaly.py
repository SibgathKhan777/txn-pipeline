import pandas as pd

DOMESTIC_MERCHANTS = [
    "swiggy", "ola", "irctc", "zomato", "bigbasket",
    "meesho", "flipkart", "nykaa", "paytm", "phonepe",
    "dmart", "jiomart", "blinkit", "zepto", "rapido",
]


def detect_anomalies(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["is_anomaly"] = False
    df["anomaly_reason"] = ""

    # Rule 1 — Statistical Outlier: amount > 3x account_id median
    if "account_id" in df.columns and "amount" in df.columns:
        numeric_amounts = pd.to_numeric(df["amount"], errors="coerce")
        df["_amount_num"] = numeric_amounts

        medians = df.groupby("account_id")["_amount_num"].median()

        for idx, row in df.iterrows():
            acct = row.get("account_id")
            amt = row.get("_amount_num")
            if pd.isna(amt) or acct not in medians.index:
                continue
            median_val = medians[acct]
            if median_val and median_val > 0 and amt > 3 * median_val:
                df.at[idx, "is_anomaly"] = True
                reason = df.at[idx, "anomaly_reason"]
                new_reason = "Amount exceeds 3x account median"
                df.at[idx, "anomaly_reason"] = (
                    reason + " | " + new_reason if reason else new_reason
                )

        df = df.drop(columns=["_amount_num"])

    # Rule 2 — Currency Mismatch: USD + domestic merchant
    if "currency" in df.columns and "merchant" in df.columns:
        for idx, row in df.iterrows():
            currency = row.get("currency")
            merchant = row.get("merchant")
            if not isinstance(merchant, str):
                continue
            if currency == "USD" and merchant.lower() in DOMESTIC_MERCHANTS:
                df.at[idx, "is_anomaly"] = True
                reason = df.at[idx, "anomaly_reason"]
                new_reason = "USD currency for domestic-only merchant"
                df.at[idx, "anomaly_reason"] = (
                    reason + " | " + new_reason if reason else new_reason
                )

    return df
