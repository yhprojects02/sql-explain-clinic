import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.analyzer import analyze_plan
from app.models import DiagnoseRequest
from app.presets import get_presets
from app.store import ClinicStore

ROOT_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and not os.environ.get(key):
            os.environ[key] = val


_load_dotenv()

store = ClinicStore(
    database_url=os.environ.get("DATABASE_URL"),
    migration_path=ROOT_DIR / "migrations" / "001_init.sql",
)

app = FastAPI(
    title="SQL Explain Clinic",
    version="1.0.0",
    description="PostgreSQL EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) bottleneck auditor & index advisor.",
)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "storageMode": store.storage_mode,
        "schema": ClinicStore.SCHEMA_NAME,
        "engine": "python3-fastapi-sql-explain-clinic",
    }


@app.get("/api/presets")
def presets():
    return {"presets": [p.model_dump() for p in get_presets()]}


@app.post("/api/diagnose")
def diagnose(req: DiagnoseRequest):
    label = (req.queryLabel or "").strip() or "Custom Query Plan"
    preset_id = (req.presetId or "").strip() or "custom"
    try:
        result = analyze_plan(label, req.planJson, storage_mode=store.storage_mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if req.save is not False:
        store.save_diagnosis(preset_id, result)
    return result.model_dump()


@app.get("/api/history")
def history():
    return {
        "storageMode": store.storage_mode,
        "diagnoses": [row.model_dump() for row in store.list_recent(15)],
    }


static_dir = ROOT_DIR / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/")
def index():
    return FileResponse(static_dir / "index.html")
