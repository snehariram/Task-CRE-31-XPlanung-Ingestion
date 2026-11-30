"""Parse XPlanGML (WFS GetFeature responses or plain XPlanGML files).

Pure lxml - no GIS libraries - so it can be unit-tested anywhere.

"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from lxml import etree

from . import codelists

log = logging.getLogger(__name__)

GML_ID = "{http://www.opengis.net/gml/3.2}id"
GML_ID_31 = "{http://www.opengis.net/gml}id"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"

ZONING_FEATURE = "BP_BaugebietsTeilFlaeche"


RANGES = {"GRZ": (0.0, 1.0), "GFZ": (0.0, 10.0), "BMZ": (0.0, 20.0)}


class ParseError(ValueError):
    pass


@dataclass
class ParseResult:
    plans: dict[str, dict[str, Any]] = field(default_factory=dict)
    bereich_to_plan: dict[str, str] = field(default_factory=dict)
    mgr_to_plan: dict[str, str] = field(default_factory=dict)   # XPlanSyn xplanMgrPlanId -> plan id
    features: list[dict[str, Any]] = field(default_factory=list)
    exceptions: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- helpers
def _local(tag: Any) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _gml_id(el: etree._Element) -> str | None:
    return el.get(GML_ID) or el.get(GML_ID_31)


def _child(el: etree._Element, name: str) -> etree._Element | None:
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _children(el: etree._Element, name: str) -> list[etree._Element]:
    return [c for c in el if _local(c.tag) == name]


def _text(el: etree._Element, name: str) -> str | None:
    c = _child(el, name)
    if c is None or c.text is None:
        return None
    value = c.text.strip()
    return value or None


def _href_id(el: etree._Element | None) -> str | None:
    if el is None:
        return None
    href = el.get(XLINK_HREF)
    if not href:
        return None
    return href.rsplit("#", 1)[-1] or None


def parse_number(raw: str | None) -> float | None:

    if raw is None:
        return None
    return float(raw.strip().replace(",", "."))


def _number(el, name: str, issues: list[str], raw: dict) -> float | None:
    value = _text(el, name)
    if value is None:
        return None
    raw[name] = value
    try:
        number = parse_number(value)
    except ValueError:
        issues.append(f"{name}: not a number ({value!r}) -> NULL")
        return None
    bounds = RANGES.get(name.replace("min", "").replace("max", "").replace("Max", "").replace("Min", ""))
    if bounds and not (bounds[0] < number <= bounds[1]):
        issues.append(f"{name}: {number} outside plausible range {bounds} -> NULL")
        return None
    return number


# --------------------------------------------------------------------------- geometry
def _find_srs(el: etree._Element) -> str | None:
    node = el
    while node is not None:
        srs = node.get("srsName")
        if srs:
            return srs
        node = node.getparent()
    return None


def _dimension(el: etree._Element, default: int = 2) -> int:
    node = el
    while node is not None:
        dim = node.get("srsDimension")
        if dim:
            return int(dim)
        node = node.getparent()
    return default


def _ring_coords(ring: etree._Element) -> list[tuple[float, float]]:

    coords: list[tuple[float, float]] = []
    pos_lists = [e for e in ring.iter() if _local(e.tag) == "posList"]
    if pos_lists:
        for pl in pos_lists:
            dim = _dimension(pl)
            values = [float(v) for v in (pl.text or "").split()]
            if len(values) % dim:
                raise ParseError("posList length is not a multiple of srsDimension")
            pts = [(values[i], values[i + 1]) for i in range(0, len(values), dim)]
            if coords and pts and coords[-1] == pts[0]:
                pts = pts[1:]  # segments share their end/start point
            coords.extend(pts)
    else:
        for pos in (e for e in ring.iter() if _local(e.tag) == "pos"):
            values = [float(v) for v in (pos.text or "").split()]
            coords.append((values[0], values[1]))
    if any(_local(e.tag) in {"Arc", "ArcString", "Circle", "CircleByCenterPoint"} for e in ring.iter()):
        raise ParseError("curved ring segments (arcs) are not supported")
    return coords


def _polygon_rings(poly: etree._Element) -> list[list[tuple[float, float]]]:

    rings = []
    for part in ("exterior", "interior"):
        for boundary in _children(poly, part):
            ring_el = next(iter(boundary), None)
            if ring_el is not None:
                rings.append(_ring_coords(ring_el))
    return rings


def parse_geometry(position: etree._Element | None) -> dict[str, Any]:

    geom = next((c for c in position if isinstance(c.tag, str)), None) if position is not None else None
    if geom is None:
        return {"srs_name": None, "polygons": []}
    srs = _find_srs(geom)
    kind = _local(geom.tag)
    polygons: list[list[list[tuple[float, float]]]] = []
    if kind in {"Polygon", "PolygonPatch"}:
        polygons.append(_polygon_rings(geom))
    elif kind in {"MultiSurface", "MultiPolygon", "Surface", "CompositeSurface"}:
        for el in geom.iter():
            if _local(el.tag) in {"Polygon", "PolygonPatch"}:
                polygons.append(_polygon_rings(el))
    else:
        raise ParseError(f"unsupported geometry type gml:{kind} (expected an area)")
    polygons = [p for p in polygons if p and p[0]]
    return {"srs_name": srs, "polygons": polygons}


# --------------------------------------------------------------------------- features
def bracket_items(text: str | None) -> list[dict[str, str]]:
    # XPlanSyn flattens sub-objects to text
    if not text:
        return []
    items = []
    for chunk in re.findall(r"\[([^\[\]]*)\]", text):
        item = {}
        for pair in chunk.split("|"):
            if ": " in pair:
                key, value = pair.split(": ", 1)
                item[key.strip()] = value.strip()
        if item:
            items.append(item)
    return items


def _ref_ids(el: etree._Element, name: str) -> list[str]:

    ids = []
    for c in _children(el, name):
        href = _href_id(c)
        if href:
            ids.append(href)
        elif c.text:
            ids.extend(re.findall(r"\[([A-Za-z0-9_\-.]+)\]", c.text))
    return ids


def _status(code: str | None, label: str | None) -> tuple[str | None, str | None, bool | None]:

    if code is None and label:
        code = codelists.RECHTSSTAND_BY_LABEL.get(label)
    label = codelists.RECHTSSTAND.get(code, label) if code else label
    binding = (code in codelists.LEGALLY_BINDING_RECHTSSTAND) if code else None
    return code, label, binding


def _parse_plan(el: etree._Element) -> dict[str, Any]:
    code, label, binding = _status(_text(el, "rechtsstand"), _text(el, "rechtsstandWert") or _text(el, "xpRechtsstand"))
    gemeinde = next((e for e in el.iter() if _local(e.tag) == "XP_Gemeinde"), None)
    if gemeinde is not None:
        muni_name, muni_key = _text(gemeinde, "gemeindeName"), _text(gemeinde, "ags")
    else:
        g = next(iter(bracket_items(_text(el, "gemeinde"))), {})
        muni_name, muni_key = g.get("Gemeinde"), g.get("Gemeindeschlüssel") or _text(el, "xpAgs")
    return {
        "plan_id": _gml_id(el),
        "plan_mgr_id": _text(el, "xplanMgrPlanId"),
        "plan_name": _text(el, "name") or _text(el, "xpPlanName"),
        "plan_number": _text(el, "nummer"),
        "legal_status_code": code,
        "legal_status": label,
        "is_legally_binding": binding,
        "in_force_date": _text(el, "inkrafttretensDatum"),
        "municipality_name": muni_name,
        "municipality_key": muni_key,
        "bereich_ids": _ref_ids(el, "bereich"),
    }


def _parse_height(el: etree._Element, issues: list[str], raw: dict) -> tuple[float | None, str | None]:
    # Largest relative maximum height. Absolute (sea-level) heights are not used.
    best: float | None = None
    reference: str | None = None
    for h in (e for e in el.iter() if _local(e.tag) == "XP_Hoehenangabe"):
        bezug = _text(h, "hoehenbezug")
        punkt = _text(h, "bezugspunkt")
        value_raw = _text(h, "hMax") or _text(h, "h") or _text(h, "hZwingend")
        raw.setdefault("hoehenangabe", []).append({"hoehenbezug": bezug, "bezugspunkt": punkt, "value": value_raw})
        if value_raw is None:
            continue
        if bezug in codelists.HOEHENBEZUG_ABSOLUT:
            issues.append(f"height {value_raw} is absolute (hoehenbezug={bezug}), not stored as max_height_m")
            continue
        try:
            value = parse_number(value_raw)
        except ValueError:
            issues.append(f"height: not a number ({value_raw!r})")
            continue
        if bezug is None:
            issues.append("height reference surface (hoehenbezug) missing; value assumed relative")
        if best is None or value > best:
            best = value
            reference = codelists.HOEHE_BEZUGSPUNKT.get(punkt, punkt)

    for h in bracket_items(_text(el, "hoehenangabe")):
        raw.setdefault("hoehenangabe", []).append(h)
        bezug = h.get("Höhenbezug")
        custom_bezug = h.get("Abweichender Höhenbezug")
        punkt = h.get("Bezugspunkt") or h.get("Abweichender Bezugspunkt")
        value_raw = h.get("Höhe Max") or h.get("Höhe") or h.get("Höhe Zwingend")
        if value_raw is None:
            continue  # only a minimum height
        if bezug and bezug.lower().startswith("absolut"):
            issues.append(f"height {value_raw} is absolute ({bezug}), not stored as max_height_m")
            continue
        if not bezug:
            issues.append(f"height {value_raw} uses a non-standard reference ({custom_bezug!r}), not stored")
            continue
        if punkt not in codelists.BUILDING_HEIGHT_POINTS:
            issues.append(f"height {value_raw} refers to {punkt!r}, not a building height; not stored")
            continue
        try:
            value = parse_number(value_raw)
        except ValueError:
            issues.append(f"height: not a number ({value_raw!r})")
            continue
        if best is None or value > best:
            best, reference = value, f"{punkt} above {bezug}"
    return best, reference


def _parse_zoning_feature(el: etree._Element) -> dict[str, Any]:
    issues: list[str] = []
    raw: dict[str, Any] = {}

    allg = _text(el, "allgArtDerBaulNutzung")
    bes = _text(el, "besondereArtDerBaulNutzung")
    raw.update({"allgArtDerBaulNutzung": allg, "besondereArtDerBaulNutzung": bes})
    if allg and allg not in codelists.ALLG_ART:
        issues.append(f"unknown allgArtDerBaulNutzung code {allg}")
    if bes and bes not in codelists.BESONDERE_ART:
        issues.append(f"unknown besondereArtDerBaulNutzung code {bes}")
    bes_label, bes_abbr = codelists.BESONDERE_ART.get(bes, (None, None)) if bes else (None, None)
    if not allg and not bes:
        issues.append("no zoning category (allg/besondereArtDerBaulNutzung) in source")

    grz = _number(el, "GRZ", issues, raw)
    grz_min = _number(el, "GRZmin", issues, raw)
    grz_max = _number(el, "GRZmax", issues, raw)
    gfz = _number(el, "GFZ", issues, raw)
    gfz_min = _number(el, "GFZmin", issues, raw)
    gfz_max = _number(el, "GFZmax", issues, raw)
    bmz = _number(el, "BMZ", issues, raw)
    z = _text(el, "Z") or _text(el, "Zmax")
    if z:
        raw["Z"] = z
    max_height, height_ref = _parse_height(el, issues, raw)

    try:
        geometry = parse_geometry(_child(el, "position"))
    except (ParseError, ValueError, IndexError) as exc:
        geometry = {"srs_name": None, "polygons": [], "error": str(exc)}

    return {
        "source_feature_type": ZONING_FEATURE,
        "source_feature_id": _gml_id(el),
        "bereich_id": next(iter(_ref_ids(el, "gehoertZuBereich")), None),
        # XPlanSyn copies some plan fields onto every feature
        "plan_mgr_id": _text(el, "xplanMgrPlanId"),
        "plan_hint": {"plan_name": _text(el, "xpPlanName"), "municipality_key": _text(el, "xpAgs"),
                      "status_label": _text(el, "xpRechtsstand")},
        "land_use_general_code": allg,
        "land_use_general": codelists.ALLG_ART.get(allg) if allg else None,
        "land_use_specific_code": bes,
        "land_use_specific": bes_label,
        "zoning_category": bes_abbr or (codelists.ALLG_ART.get(allg) if allg else None),
        # A range (GRZmin..GRZmax) is stored as grz=max, grz_min=min.
        "grz": grz if grz is not None else grz_max,
        "grz_min": grz_min,
        "gfz": gfz if gfz is not None else gfz_max,
        "gfz_min": gfz_min,
        "bmz": bmz,
        "max_storeys": int(z) if z and z.isdigit() else None,
        "max_height_m": max_height,
        "height_reference": height_ref,
        "geometry": geometry,
        "issues": issues,
        "raw_attributes": raw,
    }


def parse_document(content: bytes) -> ParseResult:

    try:
        root = etree.fromstring(content, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    except etree.XMLSyntaxError as exc:
        raise ParseError(f"invalid XML: {exc}") from exc

    result = ParseResult()
    if _local(root.tag) == "ExceptionReport":
        texts = [t.text.strip() for t in root.iter() if _local(t.tag) == "ExceptionText" and t.text]
        result.exceptions.extend(texts or ["WFS ExceptionReport without text"])
        return result

    for el in root.iter():
        name = _local(el.tag)
        if name == "BP_Plan":
            plan = _parse_plan(el)
            if plan["plan_id"]:
                result.plans[plan["plan_id"]] = plan
                for b in plan["bereich_ids"]:
                    result.bereich_to_plan.setdefault(b, plan["plan_id"])
                if plan["plan_mgr_id"]:
                    result.mgr_to_plan[plan["plan_mgr_id"]] = plan["plan_id"]
        elif name == "BP_Bereich":
            bid = _gml_id(el)
            pid = _href_id(_child(el, "gehoertZuPlan"))
            if bid and pid:
                result.bereich_to_plan[bid] = pid
        elif name == ZONING_FEATURE:
            result.features.append(_parse_zoning_feature(el))
    return result


def merge(results: Iterable[ParseResult]) -> ParseResult:
    merged = ParseResult()
    for r in results:
        merged.plans.update(r.plans)
        merged.bereich_to_plan.update(r.bereich_to_plan)
        merged.mgr_to_plan.update(r.mgr_to_plan)
        merged.features.extend(r.features)
        merged.exceptions.extend(r.exceptions)
    return merged


PLAN_FIELDS = ("plan_id", "plan_name", "plan_number", "legal_status_code", "legal_status",
               "is_legally_binding", "in_force_date", "municipality_name", "municipality_key")


def attach_plan_context(result: ParseResult) -> list[dict[str, Any]]:
    #Copy plan-level fields (status, name, municipality) onto each zoning feature.

    records = []
    for feature in result.features:
        record = {k: v for k, v in feature.items() if k != "plan_hint"}
        plan_id = (result.bereich_to_plan.get(feature.get("bereich_id") or "")
                   or result.mgr_to_plan.get(feature.get("plan_mgr_id") or ""))
        plan = result.plans.get(plan_id or "")
        for key in PLAN_FIELDS:
            record[key] = plan.get(key) if plan else None
        hint = feature.get("plan_hint") or {}
        if plan is None and any(hint.values()):
            code, label, binding = _status(None, hint.get("status_label"))
            record.update({"plan_name": hint.get("plan_name"), "municipality_key": hint.get("municipality_key"),
                           "legal_status_code": code, "legal_status": label, "is_legally_binding": binding})
            record["issues"] = record["issues"] + ["BP_Plan record not loaded; plan name/status taken from the feature"]
        elif plan is None:
            record["issues"] = record["issues"] + ["plan not resolvable (no BP_Plan/BP_Bereich link); status unknown"]
        records.append(record)
    return records
