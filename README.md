# Alemeno TXN Pipeline

An AI-Powered Transaction Processing Pipeline built 

**Stack:** FastAPI · Celery · PostgreSQL · Redis · Google Gemini 2.5 Flash · Docker

---

## Features

- Upload any CSV of financial transactions via REST API or a browser UI
- Automatic data cleaning — deduplication, date normalization, amount stripping, currency/status normalization
- Anomaly detection — statistical outliers (3× account median) and currency mismatches (USD on domestic merchants)
- LLM-powered classification — uncategorised transactions are classified by Gemini into 8 categories
- AI narrative summary — Gemini generates a risk-level assessment and spend narrative per job
- Fully async processing via Celery + Redis; API returns immediately with a job ID
- All results persisted in PostgreSQL and queryable via REST endpoints

---

## Project Structure

```
alemeno-txn-pipeline/
├── docker-compose.yml
├── .env.example
├── sample_transactions.csv
└── app/
    ├── Dockerfile
    ├── requirements.txt
    ├── main.py
    ├── config.py
    ├── database.py
    ├── models.py
    ├── schemas.py
    ├── static/
    │   └── index.html          ← browser UI
    ├── routers/
    │   └── jobs.py
    ├── services/
    │   ├── cleaner.py          ← data cleaning
    │   ├── anomaly.py          ← anomaly detection
    │   └── llm_service.py      ← Gemini integration
    └── worker/
        ├── celery_app.py
        └── tasks.py            ← main processing pipeline
```

---

## Quick Start

### 1. Clone the repo

```bash
git clone <repo-url>
cd alemeno-txn-pipeline
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and set your Gemini API key:

```
DATABASE_URL=postgresql://postgres:postgres@db:5432/txndb
REDIS_URL=redis://redis:6379/0
GEMINI_API_KEY=AIza...your_key_here...
```

### 3. Start all services

```bash
docker compose up --build
```

All 4 services start automatically. The API is ready at **http://localhost:8000**.

---

## Getting a Free Gemini API Key

1. Go to **[aistudio.google.com](https://aistudio.google.com)**
2. Sign in with a Google account
3. Click **Get API Key** → **Create API key in new project**
4. Copy the key (starts with `AIza...`) and paste it into `.env`

> Use **Create API key in new project** to ensure the free tier quota is available.

---

## Architecture

```
┌─────────────┐   multipart/form   ┌──────────────────────┐
│  Browser UI  │ ────────────────▶ │   FastAPI  :8000      │
│  /ui         │                   │                        │
└─────────────┘                   └──────────┬─────────────┘
                                             │ .delay(job_id, csv)
                                             ▼
                                   ┌──────────────────────┐
                                   │   Redis  (broker)     │
                                   └──────────┬────────────┘
                                             │ dequeue
                                             ▼
                                   ┌──────────────────────┐
                                   │   Celery Worker       │
                                   │  1. parse CSV         │
                                   │  2. clean data        │
                                   │  3. detect anomalies  │
                                   │  4. LLM classify      │
                                   │  5. persist rows      │
                                   │  6. LLM summary       │
                                   └──────────┬────────────┘
                                             │ write
                                             ▼
                                   ┌──────────────────────┐
                                   │   PostgreSQL  :5432   │
                                   │   jobs                │
                                   │   transactions        │
                                   │   job_summaries       │
                                   └──────────────────────┘
```

| Service | Image | Role |
|---------|-------|------|
| **db** | postgres:15 | Stores jobs, transactions, summaries |
| **redis** | redis:7-alpine | Celery broker and result backend |
| **api** | python:3.11-slim | FastAPI — uploads, status, results, UI |
| **worker** | python:3.11-slim | Celery — runs the full processing pipeline |

---

## Processing Pipeline

Every uploaded CSV goes through 6 steps inside the Celery worker:

| Step | What happens |
|------|-------------|
| **1. Parse** | `pd.read_csv()` into a DataFrame |
| **2. Clean** | Deduplicate rows · parse DD-MM-YYYY and YYYY/MM/DD dates · strip `$` and commas from amounts · uppercase currency/status · fill blank categories → `Uncategorised` · auto-generate missing `txn_id` |
| **3. Anomaly Detection** | Flag if `amount > 3× account_id median` · Flag if `currency=USD` and merchant is in domestic-only list (Swiggy, Zomato, Ola, IRCTC, etc.) |
| **4. LLM Classify** | Batch uncategorised rows (15/call) → Gemini assigns: Food, Shopping, Travel, Transport, Utilities, Cash Withdrawal, Entertainment, Other |
| **5. Persist** | Bulk-insert all Transaction rows into PostgreSQL |
| **6. LLM Summary** | Single Gemini call → total spend by currency, top 3 merchants, 2–3 sentence narrative, risk level (low / medium / high) |

---

## Browser UI

Open **http://localhost:8000/ui** in your browser for a point-and-click interface to:
- Upload a CSV file
- Track job status in real time
- View the full results table, anomaly list, category breakdown, and AI summary

---

## API Reference

### Upload CSV
```bash
curl -X POST http://localhost:8000/jobs/upload \
  -F "file=@sample_transactions.csv"
```
Returns `job_id` immediately. Processing happens in the background.

### Check job status
```bash
curl http://localhost:8000/jobs/{job_id}/status
```
Returns `pending` → `processing` → `completed` / `failed`.  
When completed, includes the full AI summary.

### Get full results
```bash
curl http://localhost:8000/jobs/{job_id}/results
```
Returns all transactions, anomaly list, category breakdown, and summary.

### List all jobs
```bash
curl http://localhost:8000/jobs
```

### Filter by status
```bash
curl "http://localhost:8000/jobs?status=completed"
```

### Health check
```bash
curl http://localhost:8000/
# {"status": "ok"}
```

---

## Sample CSV

`sample_transactions.csv` (25 rows) is included with intentional data quality issues to demonstrate the cleaning pipeline:

| Issue | Count |
|-------|-------|
| Blank `txn_id` | 2 (auto-filled with UUID) |
| DD-MM-YYYY date format | 3 (normalized) |
| Dollar-prefixed amounts (`$1200`) | 2 (stripped) |
| Lowercase currency (`inr`) | 2 (uppercased) |
| Lowercase status (`success`) | 2 (uppercased) |
| Blank category | 2 (LLM classified) |
| Exact duplicate row | 1 (removed) |
| USD on domestic merchant (Swiggy) | 1 (anomaly flagged) |
| Very large amount (₹99,999) | 1 (statistical outlier flagged) |

---

## Environment Variables

| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | PostgreSQL connection string |
| `REDIS_URL` | Redis connection string |
| `GEMINI_API_KEY` | Google AI Studio API key (`AIza...`) |

---

## Useful Commands

```bash
# Start everything
docker compose up --build

# Rebuild only api and worker (after code changes)
docker compose up --build api worker

# View worker logs
docker logs -f alemeno-txn-pipeline-worker-1

# View api logs
docker logs -f alemeno-txn-pipeline-api-1

# Stop all services
docker compose down

# Stop and wipe the database
docker compose down -v
```
