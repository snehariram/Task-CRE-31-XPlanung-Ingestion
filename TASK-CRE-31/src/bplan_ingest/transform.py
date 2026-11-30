"""Turn parsed records into staging rows: geometry validation, stable keys, hashes, dedup."""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from shapely import normalize

from .geometry import GeometryRejected, build_geometry

log = logging.getLogger(__name__)

ATTRIBUTE_FIELDS = (
    "plan_id", "plan_name", "plan_number", "municipality_name", "municipality_key",
    "legal_status_code", "legal_status", "is_legally_binding", "in_force_date",
    "land_use_general_code", "land_use_general", "land_use_specific_code", "land_use_specific",
    "zoning_category", "grz", "grz_min", "gfz", "gfz_min", "bmz", "max_storeys",
    "max_height_m", "height_reference",
)


@dataclass
class TransformResult:
    rows: list[dict[str, Any]] = field(default_factory=list)
    rejects: list[dict[str, Any]] = field(default_factory=list)
    duplicates: int = 0


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_date(value: str | None, issues: list[str]) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        issues.append(f"inkrafttretensDatum not ISO date ({value!r}) -> NULL")
        return None


def transform_records(records: list[dict[str, Any]], source_system: str, source_url: str,
                      default_srs: str | None = None) -> TransformResult:
    out = TransformResult()
    seen: dict[str, str] = {}

    for rec in records:
        fid = rec.get("source_feature_id")
        try:
            g = build_geometry(rec["geometry"], default_srs=default_srs)
        except GeometryRejected as exc:
            out.rejects.append({
                "source_feature_type": rec["source_feature_type"],
                "source_feature_id": fid,
                "reason": str(exc),
                "raw_attributes": rec.get("raw_attributes", {}),
            })
            continue

        issues = list(rec.get("issues", [])) + g.issues
        geom = normalize(g.geom)
        wkb = geom.wkb
        attrs = {k: rec.get(k) for k in ATTRIBUTE_FIELDS}
        attrs["in_force_date"] = _clean_date(attrs["in_force_date"], issues)

        if fid:
            key_strategy = "gml_id"
            stable_key = _sha256(f"{source_system}|{rec['source_feature_type']}|{fid}")
        else:
            key_strategy = "plan_number+geometry"
            stable_key = _sha256(f"{source_system}|{rec['source_feature_type']}|{attrs['plan_number']}|{wkb.hex()}")
            issues.append("no gml:id; stable key derived from plan number + geometry")

        content_hash = _sha256(json.dumps(attrs, sort_keys=True, default=str) + "|" + wkb.hex()
                               + "|" + g.source_srs)

        if stable_key in seen:
            out.duplicates += 1
            level = log.info if seen[stable_key] == content_hash else log.warning
            level("duplicate feature %s in batch (%s) - first occurrence kept", fid,
                  "identical" if seen[stable_key] == content_hash else "DIFFERENT content")
            continue
        seen[stable_key] = content_hash

        out.rows.append({
            "stable_key": stable_key,
            "key_strategy": key_strategy,
            "source_system": source_system,
            "source_url": source_url,
            "source_feature_type": rec["source_feature_type"],
            "source_feature_id": fid,
            "source_srs": g.source_srs,
            **attrs,
            "geom_wkb": wkb,
            "area_m2": round(geom.area, 2),
            "geom_was_repaired": g.was_repaired,
            "validation_issues": issues,
            "raw_attributes": rec.get("raw_attributes", {}),
            "content_hash": content_hash,
        })
    return out
