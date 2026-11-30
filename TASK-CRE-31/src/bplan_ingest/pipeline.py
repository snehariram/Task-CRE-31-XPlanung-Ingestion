"""End-to-end run: extract (WFS or file) -> parse -> transform -> load. Logs counts."""
from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any

from .config import Settings
from .parser import ParseResult, attach_plan_context, merge, parse_document
from .transform import transform_records

log = logging.getLogger(__name__)


def extract_from_files(paths: list[Path]) -> ParseResult:
    return merge(parse_document(p.read_bytes()) for p in paths)


def extract_from_wfs(settings: Settings) -> ParseResult:
    from .wfs_client import WfsClient  # imported lazily so file mode works offline

    auth = (settings.wfs_user, settings.wfs_password) if settings.wfs_user else None
    client = WfsClient(
        settings.wfs_url, version=settings.wfs_version, page_size=settings.page_size,
        max_features=settings.max_features,
        timeout=(settings.connect_timeout_s, settings.read_timeout_s),
        max_retries=settings.max_retries, min_interval_s=settings.min_request_interval_s, auth=auth,
    )
    results = []
    for typename in settings.wfs_typenames:
        for page in client.iter_pages(typename):
            results.append(parse_document(page))
    log.info("WFS requests made: %d", client.requests_made)
    return merge(results)


def run(settings: Settings, input_files: list[Path] | None = None, dry_run: bool = False,
        init_schema: bool = False, output_sample: Path | None = None) -> dict[str, Any]:
    run_id = str(uuid.uuid4())
    log.info("ingest run %s started (source=%s)", run_id, "file" if input_files else "wfs")

    if input_files:
        parsed = extract_from_files(input_files)
        source_url = ",".join(p.name for p in input_files)
    else:
        parsed = extract_from_wfs(settings)
        source_url = settings.wfs_url

    if parsed.exceptions:
        raise RuntimeError(f"source returned exceptions: {parsed.exceptions}")

    records = attach_plan_context(parsed)
    result = transform_records(records, settings.source_system, source_url)

    summary: dict[str, Any] = {
        "run_id": run_id,
        "processed": len(records),
        "plans_found": len(parsed.plans),
        "valid_rows": len(result.rows),
        "duplicates_in_batch": result.duplicates,
        "rejected": len(result.rejects),
        "geometries_repaired": sum(r["geom_was_repaired"] for r in result.rows),
    }
    for rej in result.rejects:
        log.warning("rejected %s: %s", rej["source_feature_id"], rej["reason"])

    if output_sample:
        output_sample.parent.mkdir(parents=True, exist_ok=True)
        with output_sample.open("w", encoding="utf-8") as fh:
            for row in result.rows:
                sample = {k: v for k, v in row.items() if k != "geom_wkb"}
                from shapely import wkb as shapely_wkb
                sample["geom_wkt_25832"] = shapely_wkb.loads(row["geom_wkb"]).wkt
                fh.write(json.dumps(sample, default=str, ensure_ascii=False) + "\n")
        log.info("wrote %d sample rows to %s", len(result.rows), output_sample)

    if dry_run:
        summary.update({"inserted": 0, "updated": 0, "unchanged": 0, "failed": 0, "dry_run": True})
    else:
        from .loader import StagingLoader, make_engine

        loader = StagingLoader(make_engine(settings.require_db_uri()), settings.target_table)
        if init_schema:
            loader.init_schema()
        summary.update(loader.load(result.rows, result.rejects, run_id))

    log.info("SUMMARY %s", json.dumps(summary))
    return summary
