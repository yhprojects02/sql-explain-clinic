from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque, List, Optional

from app.models import DiagnoseResponse, HistoryRow

try:
    import psycopg
except ImportError:
    psycopg = None  # type: ignore


class ClinicStore:
    SCHEMA_NAME = "sql_explain_clinic"

    def __init__(self, database_url: Optional[str], migration_path: Path) -> None:
        self._database_url = (database_url or "").strip()
        self._storage_mode = "memory"
        self._mem: Deque[HistoryRow] = deque(maxlen=25)
        self._mem_seq = 1

        if self._database_url and psycopg is not None and self._database_url.startswith(("postgres://", "postgresql://")):
            self._try_init_postgres(migration_path)

    @property
    def storage_mode(self) -> str:
        return self._storage_mode

    def _try_init_postgres(self, migration_path: Path) -> None:
        try:
            with psycopg.connect(self._database_url, connect_timeout=4) as conn:
                if migration_path.exists():
                    sql = migration_path.read_text(encoding="utf-8")
                    with conn.cursor() as cur:
                        cur.execute(sql)
                    conn.commit()
            self._storage_mode = "postgres"
            print(f"[ClinicStore] Connected to PostgreSQL schema: {self.SCHEMA_NAME}")
        except Exception as exc:
            self._storage_mode = "memory"
            print(f"[ClinicStore] PostgreSQL unreachable, using memory fallback: {exc}")

    def save_diagnosis(self, preset_id: str, res: DiagnoseResponse) -> None:
        if self._storage_mode == "postgres" and psycopg is not None:
            try:
                with psycopg.connect(self._database_url, connect_timeout=4) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO sql_explain_clinic.plan_diagnoses
                            (preset_id, query_label, verdict, health_score, execution_ms, bottleneck_count, buffer_hit_pct)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                preset_id[:64],
                                res.queryLabel[:160],
                                res.verdict[:32],
                                res.healthScore,
                                res.metrics.executionMs,
                                len(res.findings),
                                res.metrics.bufferHitPct,
                            ),
                        )
                    conn.commit()
                return
            except Exception as exc:
                print(f"[ClinicStore] Postgres write failed, falling back to memory: {exc}")

        row = HistoryRow(
            id=self._mem_seq,
            presetId=preset_id[:64],
            queryLabel=res.queryLabel[:160],
            verdict=res.verdict,
            healthScore=res.healthScore,
            executionMs=res.metrics.executionMs,
            bottleneckCount=len(res.findings),
            bufferHitPct=res.metrics.bufferHitPct,
            createdAt=datetime.now(timezone.utc).isoformat(),
        )
        self._mem_seq += 1
        self._mem.appendleft(row)

    def list_recent(self, limit: int = 15) -> List[HistoryRow]:
        safe_limit = max(1, min(limit, 50))
        if self._storage_mode == "postgres" and psycopg is not None:
            try:
                rows: List[HistoryRow] = []
                with psycopg.connect(self._database_url, connect_timeout=4) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            SELECT id, preset_id, query_label, verdict, health_score,
                                   execution_ms, bottleneck_count, buffer_hit_pct, created_at
                            FROM sql_explain_clinic.plan_diagnoses
                            ORDER BY created_at DESC
                            LIMIT %s
                            """,
                            (safe_limit,),
                        )
                        for r in cur.fetchall():
                            created = r[8].astimezone(timezone.utc).isoformat() if hasattr(r[8], "astimezone") else str(r[8])
                            rows.append(
                                HistoryRow(
                                    id=int(r[0]),
                                    presetId=str(r[1]),
                                    queryLabel=str(r[2]),
                                    verdict=str(r[3]),
                                    healthScore=int(r[4]),
                                    executionMs=round(float(r[5]), 2),
                                    bottleneckCount=int(r[6]),
                                    bufferHitPct=round(float(r[7]), 1),
                                    createdAt=created,
                                )
                            )
                return rows
            except Exception as exc:
                print(f"[ClinicStore] Postgres read failed, returning memory fallback: {exc}")

        return list(self._mem)[:safe_limit]
