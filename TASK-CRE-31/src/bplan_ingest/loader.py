"""Idempotent upsert into iris_staging (PostgreSQL 16 / PostGIS 3.4)."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .config import DEFAULT_TARGET_TABLE, assert_staging_table

log = logging.getLogger(__name__)

DDL_FILE = Path(__file__).resolve().parents[2] / "sql" / "001_create_staging_tables.sql"

COLUMNS = (
    "stable_key", "key_strategy", "source_system", "source_url", "source_feature_type",
    "source_feature_id", "source_srs", "plan_id", "plan_name", "plan_number",
    "municipality_name", "municipality_key", "legal_status_code", "legal_status",
    "is_legally_binding", "in_force_date", "land_use_general_code", "land_use_general",
    "land_use_specific_code", "land_use_specific", "zoning_category", "grz", "grz_min",
    "gfz", "gfz_min", "bmz", "max_storeys", "max_height_m", "height_reference",
    "area_m2", "geom_was_repaired", "validation_issues", "raw_attributes", "content_hash",
)
JSON_COLUMNS = {"validation_issues", "raw_attributes"}


def make_engine(db_uri: str) -> Engine:
    return create_engine(db_uri, pool_pre_ping=True, connect_args={"connect_timeout": 10})


class StagingLoader:
    def __init__(self, engine: Engine, table: str = DEFAULT_TARGET_TABLE):
        self.engine = engine
        self.table = assert_staging_table(table)
        self.rejects_table = assert_staging_table(f"{table}_rejects")
        self._upsert_sql = text(self._build_upsert())
        self._reject_sql = text(
            f"INSERT INTO {self.rejects_table} "
            "(ingest_run_id, source_feature_type, source_feature_id, reason, raw_attributes) "
            "VALUES (CAST(:run_id AS uuid), :source_feature_type, :source_feature_id, :reason, "
            "CAST(:raw_attributes AS jsonb))"
        )

    def _build_upsert(self) -> str:
        values = []
        for c in COLUMNS:
            if c in JSON_COLUMNS:
                values.append(f"CAST(:{c} AS jsonb)")
            elif c == "in_force_date":
                values.append(f"CAST(:{c} AS date)")
            else:
                values.append(f":{c}")
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS if c != "stable_key")
        return (
            f"INSERT INTO {self.table} ({', '.join(COLUMNS)}, geom, ingest_run_id) "
            f"VALUES ({', '.join(values)}, ST_Multi(ST_GeomFromWKB(:geom_wkb, 25832)), CAST(:run_id AS uuid)) "
            f"ON CONFLICT (stable_key) DO UPDATE SET {updates}, geom = EXCLUDED.geom, "
            f"ingest_run_id = EXCLUDED.ingest_run_id, updated_at = now() "
            # Only touch the row when something actually changed -> re-runs are no-ops.
            f"WHERE {self.table}.content_hash IS DISTINCT FROM EXCLUDED.content_hash "
            f"RETURNING (xmax = 0) AS inserted"
        )

    def init_schema(self) -> None:
        ddl = DDL_FILE.read_text(encoding="utf-8")
        if self.table != DEFAULT_TARGET_TABLE:
            # rename table, index and constraint names together (index names are schema-wide)
            ddl = ddl.replace(DEFAULT_TARGET_TABLE.split(".")[1], self.table.split(".")[1])
        with self.engine.begin() as conn:
            conn.exec_driver_sql(ddl)
        log.info("staging DDL applied to %s", self.table)

    def load(self, rows: list[dict[str, Any]], rejects: list[dict[str, Any]], run_id: str) -> dict[str, int]:
        counts = {"inserted": 0, "updated": 0, "unchanged": 0, "failed": 0, "rejects_logged": 0}
        with self.engine.begin() as conn:
            for row in rows:
                params = {c: (json.dumps(row[c], default=str) if c in JSON_COLUMNS else row.get(c)) for c in COLUMNS}
                params["geom_wkb"] = row["geom_wkb"]
                params["run_id"] = run_id
                try:
                    with conn.begin_nested():  # savepoint: one bad row doesn't abort the batch
                        result = conn.execute(self._upsert_sql, params).first()
                except SQLAlchemyError as exc:
                    counts["failed"] += 1
                    log.error("DB write failed for %s: %s", row.get("source_feature_id"), str(exc).splitlines()[0])
                    rejects = rejects + [{
                        "source_feature_type": row["source_feature_type"],
                        "source_feature_id": row.get("source_feature_id"),
                        "reason": f"db error: {str(exc).splitlines()[0][:500]}",
                        "raw_attributes": row.get("raw_attributes", {}),
                    }]
                    continue
                if result is None:
                    counts["unchanged"] += 1
                elif result.inserted:
                    counts["inserted"] += 1
                else:
                    counts["updated"] += 1

            for rej in rejects:
                conn.execute(self._reject_sql, {
                    "run_id": run_id,
                    "source_feature_type": rej["source_feature_type"],
                    "source_feature_id": rej.get("source_feature_id"),
                    "reason": rej["reason"],
                    "raw_attributes": json.dumps(rej.get("raw_attributes", {}), default=str),
                })
                counts["rejects_logged"] += 1
        return counts
