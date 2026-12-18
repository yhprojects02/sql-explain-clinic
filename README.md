# SQL Explain Clinic

PostgreSQL `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` execution plan auditor, bottleneck visualizer, and safe `CREATE INDEX CONCURRENTLY` advisor built with **Python 3.11 + FastAPI**, **PostgreSQL (`psycopg` v3)**, and a light-first architectural Vanilla ES Modules frontend.

Live Demo: **https://sql-explain-clinic-demo.easyflowtech.com**

## Why This Exists

When a production PostgreSQL query suddenly takes 500 ms or 2 seconds, raw `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` trees are dense and easy to misread under pressure. **SQL Explain Clinic** parses the execution plan into an exclusive-time operator tree and surfaces the exact root causes:

- **Sequential scans discarding thousands of rows** (`SEQ_SCAN_LARGE_FILTER`) with automatic filter-column extraction to synthesize `CREATE INDEX CONCURRENTLY ...`
- **External disk sort spills** (`DISK_SORT_SPILL`) and **multi-batch hash spills** (`HASH_BATCH_SPILL`) caused by undersized `work_mem`
- **Nested loop amplification** (`NESTED_LOOP_AMPLIFICATION`) where an inner scan executes thousands of times
- **Stale planner row estimates** (`ROW_ESTIMATE_DRIFT`) where `Plan Rows` vs `Actual Rows` diverges by >= 10x
- **Visibility-map heap fetches** (`INDEX_ONLY_HEAP_FETCHES`) on `Index Only Scan` operators needing `VACUUM (ANALYZE)`
- **Low shared buffer hit ratios** (`LOW_BUFFER_HIT_RATIO`) indicating excessive disk page reads

## Tech Stack

- **Backend**: Python 3.11 + FastAPI + Uvicorn + Pydantic v2
- **Database**: PostgreSQL 16 via `psycopg[binary]` v3 (isolated schema `sql_explain_clinic`, auto-applying `migrations/001_init.sql` with in-memory fallback)
- **Frontend**: Vanilla ES Modules + Light-first architectural CSS (`Space Grotesk` + `IBM Plex Mono`, `Motion: On / Reduced` toggle)
- **Container & CI/CD**: `python:3.11-slim` Docker image built to GHCR (`linux/amd64`) via GitHub Actions and deployed on Dokploy

## Local Development

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python3 -m unittest discover -s tests -v
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Runtime status, `storageMode` (`postgres` or `memory`), and active schema |
| `GET` | `/api/presets` | Returns 4 realistic PostgreSQL `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` scenarios |
| `POST` | `/api/diagnose` | Analyzes a JSON execution plan, persists summary metrics, and returns bottlenecks, operator tree, and fix SQL |
| `GET` | `/api/history` | Returns the latest 15 persisted clinic diagnoses |
