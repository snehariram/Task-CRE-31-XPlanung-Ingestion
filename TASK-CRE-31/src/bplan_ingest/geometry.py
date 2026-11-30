"""Geometry building, CRS verification/reprojection and validation (shapely + pyproj)."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

from .crs import SUPPORTED_INPUT_EPSG, TARGET_EPSG, coordinates_are_lat_lon, parse_epsg


class GeometryRejected(ValueError):
    """Feature geometry can't be used; the feature goes to the rejects table."""


@dataclass
class GeometryResult:
    geom: MultiPolygon          # valid, non-empty, EPSG:25832
    source_srs: str
    source_epsg: int
    was_repaired: bool
    issues: list[str]


@lru_cache(maxsize=16)
def _transformer(epsg: int, lat_lon: bool) -> Transformer:

    return Transformer.from_crs(f"EPSG:{epsg}", f"EPSG:{TARGET_EPSG}", always_xy=not lat_lon)


def _polygonal_parts(geom: BaseGeometry) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    if hasattr(geom, "geoms"):  # GeometryCollection from make_valid
        parts: list[Polygon] = []
        for g in geom.geoms:
            parts.extend(_polygonal_parts(g))
        return parts
    return []  # points / lines are dropped


def build_geometry(parsed: dict, default_srs: str | None = None) -> GeometryResult:
    # Turn parser output into a valid MultiPolygon in EPSG:25832, or raise GeometryRejected.
    if parsed.get("error"):
        raise GeometryRejected(f"geometry parse error: {parsed['error']}")
    polygons = parsed.get("polygons") or []
    if not polygons:
        raise GeometryRejected("empty geometry")

    srs = parsed.get("srs_name") or default_srs
    if not srs:
        raise GeometryRejected("no srsName on geometry or document; CRS can't be verified")
    epsg = parse_epsg(srs)
    if epsg is None:
        raise GeometryRejected(f"unparseable srsName {srs!r}")
    if epsg not in SUPPORTED_INPUT_EPSG:
        raise GeometryRejected(f"unsupported input CRS EPSG:{epsg}")

    issues: list[str] = []
    shapes = []
    for rings in polygons:
        exterior, *holes = rings
        if len(exterior) < 3:
            issues.append("ring with fewer than 3 points dropped")
            continue
        shapes.append(Polygon(exterior, [h for h in holes if len(h) >= 3]))
    if not shapes:
        raise GeometryRejected("no usable polygon rings")
    geom: BaseGeometry = MultiPolygon(shapes) if len(shapes) > 1 else shapes[0]

    if epsg != TARGET_EPSG:
        lat_lon = coordinates_are_lat_lon(srs, epsg)
        geom = transform(_transformer(epsg, lat_lon).transform, geom)
        issues.append(f"reprojected EPSG:{epsg} -> EPSG:{TARGET_EPSG}")

    was_repaired = False
    if not geom.is_valid:
        geom = make_valid(geom)
        was_repaired = True
        issues.append("invalid geometry repaired with shapely.make_valid()")

    parts = [p for p in _polygonal_parts(geom) if not p.is_empty and p.area > 0]
    if not parts:
        raise GeometryRejected("no polygonal area left after validation")
    result = MultiPolygon(parts)
    if not result.is_valid:  # parts of a repaired collection can touch/overlap
        result = MultiPolygon(_polygonal_parts(make_valid(result.buffer(0))))
    if result.is_empty or not result.is_valid:
        raise GeometryRejected("geometry still invalid after repair")

    return GeometryResult(result, srs, epsg, was_repaired, issues)
