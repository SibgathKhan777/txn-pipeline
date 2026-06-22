import json
import logging
import re

from google import genai
from tenacity import retry, stop_after_attempt, wait_exponential

from config import settings

logger = logging.getLogger(__name__)

client = genai.Client(api_key=settings.GEMINI_API_KEY)


def _strip_markdown(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```json\s*", "", text)
    text = re.sub(r"^```\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _call_classify_batch(batch: list) -> str:
    prompt = (
        "You are a financial transaction classifier. Classify each transaction "
        "into exactly one of these categories: Food, Shopping, Travel, Transport, "
        "Utilities, Cash Withdrawal, Entertainment, Other.\n\n"
        "Respond ONLY with a valid JSON array. Each element must have \"txn_id\" "
        "and \"category\" fields. No explanation, no markdown, no code blocks. "
        "Just the raw JSON array.\n\n"
        f"Transactions to classify:\n{json.dumps(batch, indent=2)}"
    )
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return response.text


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _call_narrative(transactions: list, anomaly_count: int) -> str:
    prompt = (
        "You are a financial analyst. Analyze these transactions and return ONLY "
        "a valid JSON object with exactly these fields:\n\n"
        "{\n"
        "  \"total_spend_inr\": <sum of all INR transactions as float>,\n"
        "  \"total_spend_usd\": <sum of all USD transactions as float>,\n"
        "  \"top_merchants\": [<top 3 merchant names by total spend>],\n"
        "  \"anomaly_count\": <integer>,\n"
        "  \"narrative\": \"<2-3 sentences summarizing spending patterns>\",\n"
        "  \"risk_level\": \"<one of: low, medium, high>\"\n"
        "}\n\n"
        "Risk level logic:\n"
        "  - high if anomaly_count >= 5 or any single txn > 50000 INR\n"
        "  - medium if anomaly_count >= 2 or any single txn > 10000 INR\n"
        "  - low otherwise\n\n"
        "No markdown, no explanation. Raw JSON only.\n\n"
        f"Transaction data:\n{json.dumps(transactions[:50], indent=2)}\n\n"
        f"Anomaly count: {anomaly_count}"
    )
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return response.text


def classify_transactions_batch(transactions: list) -> list:
    batch_size = 15
    result_map = {t["txn_id"]: t for t in transactions}

    for i in range(0, len(transactions), batch_size):
        batch = transactions[i : i + batch_size]
        batch_input = [
            {
                "txn_id": t.get("txn_id"),
                "merchant": t.get("merchant"),
                "amount": t.get("amount"),
                "currency": t.get("currency"),
                "notes": t.get("notes"),
            }
            for t in batch
        ]

        raw_response = ""
        try:
            raw_response = _call_classify_batch(batch_input)
            cleaned = _strip_markdown(raw_response)
            parsed = json.loads(cleaned)

            for item in parsed:
                txn_id = item.get("txn_id")
                category = item.get("category", "Uncategorised")
                if txn_id and txn_id in result_map:
                    result_map[txn_id]["llm_category"] = category
                    result_map[txn_id]["llm_raw_response"] = raw_response
                    result_map[txn_id]["llm_failed"] = False

        except Exception as exc:
            logger.warning("LLM classify batch failed: %s", exc)
            for t in batch:
                tid = t.get("txn_id")
                if tid and tid in result_map:
                    result_map[tid]["llm_category"] = "Uncategorised"
                    result_map[tid]["llm_raw_response"] = raw_response
                    result_map[tid]["llm_failed"] = True

    return list(result_map.values())


def generate_narrative_summary(transactions: list, anomaly_count: int) -> dict:
    fallback = {
        "total_spend_inr": 0,
        "total_spend_usd": 0,
        "top_merchants": [],
        "anomaly_count": anomaly_count,
        "narrative": "Summary generation failed.",
        "risk_level": "unknown",
    }

    try:
        raw_response = _call_narrative(transactions, anomaly_count)
        cleaned = _strip_markdown(raw_response)
        return json.loads(cleaned)
    except Exception as exc:
        logger.warning("LLM narrative summary failed: %s", exc)
        return fallback
