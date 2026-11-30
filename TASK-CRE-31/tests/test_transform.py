"""Geometry + transform tests - need shapely/pyproj (run inside Docker)."""
import pytest

pytest.importorskip("shapely")
pytest.importorskip("pyproj")

from shapely import wkb  # noqa: E402

from bplan_ingest.geometry import GeometryRejected, build_geometry  # noqa: E402
from bplan_ingest.parser import attach_plan_context, parse_document  # noqa: E402
from bplan_ingest.transform import transform_records  # noqa: E402

# Rough Saxony-Anhalt extent in EPSG:25832
MIN_E, MAX_E, MIN_N, MAX_N = 580_000, 820_000, 5_620_000, 5_900_000


@pytest.fixture
def result(fixture_bytes):
    records = attach_plan_context(parse_document(fixture_bytes))
    return transform_records(records, "TEST", "fixture")


def _row(result, fid):
    return next(r for r in result.rows if r["source_feature_id"] == fid)


def test_counts(result):
    assert len(result.rows) == 5
    assert result.duplicates == 1
    assert {r["source_feature_id"] for r in result.rejects} == {"GML_TF_005", "GML_TF_006"}
    reasons = {r["source_feature_id"]: r["reason"] for r in result.rejects}
    assert "empty" in reasons["GML_TF_005"]
    assert "srsName" in reasons["GML_TF_006"]


def test_all_geometries_valid_multipolygons_in_target_area(result):
    for row in result.rows:
        g = wkb.loads(row["geom_wkb"])
        assert g.geom_type == "MultiPolygon" and g.is_valid and not g.is_empty
        minx, miny, maxx, maxy = g.bounds
        assert MIN_E < minx < maxx < MAX_E and MIN_N < miny < maxy < MAX_N


def test_reprojection_from_25833(result):
    row = _row(result, "GML_TF_003")
    assert row["source_srs"] == "EPSG:25833"
    assert any("reprojected EPSG:25833" in i for i in row["validation_issues"])
    assert 38_000 < row["area_m2"] < 42_000  # 200 m x 200 m, small scale distortion


def test_bowtie_repaired(result):
    row = _row(result, "GML_TF_004")
    assert row["geom_was_repaired"] is True
    assert row["area_m2"] == pytest.approx(5000, rel=0.01)  # two triangles of 2,500 m²


def test_hole_kept(result):
    assert _row(result, "GML_TF_002")["area_m2"] == pytest.approx(200 * 150 - 40 * 40)


def test_stable_keys_and_hashes_are_deterministic(fixture_bytes):
    def run():
        recs = attach_plan_context(parse_document(fixture_bytes))
        return {r["stable_key"]: r["content_hash"] for r in transform_records(recs, "TEST", "f").rows}
    assert run() == run()


def test_content_change_changes_hash_not_key(fixture_bytes):
    changed = fixture_bytes.replace(b"<xplan:GRZ>0.4</xplan:GRZ>", b"<xplan:GRZ>0.45</xplan:GRZ>")
    a = {r["source_feature_id"]: r for r in transform_records(attach_plan_context(parse_document(fixture_bytes)), "T", "f").rows}
    b = {r["source_feature_id"]: r for r in transform_records(attach_plan_context(parse_document(changed)), "T", "f").rows}
    assert a["GML_TF_001"]["stable_key"] == b["GML_TF_001"]["stable_key"]
    assert a["GML_TF_001"]["content_hash"] != b["GML_TF_001"]["content_hash"]
    assert a["GML_TF_002"]["content_hash"] == b["GML_TF_002"]["content_hash"]


def test_lat_lon_input_is_handled():
    # urn form of EPSG:4326 => lat/lon order (Magdeburg ~52.13 N, 11.63 E)
    parsed = {"srs_name": "urn:ogc:def:crs:EPSG::4326",
              "polygons": [[[(52.13, 11.63), (52.13, 11.64), (52.14, 11.64), (52.14, 11.63), (52.13, 11.63)]]]}
    g = build_geometry(parsed).geom
    minx, miny, _, _ = g.bounds
    assert MIN_E < minx < MAX_E and MIN_N < miny < MAX_N


def test_unknown_crs_rejected():
    with pytest.raises(GeometryRejected, match="unsupported"):
        build_geometry({"srs_name": "EPSG:3857", "polygons": [[[(0, 0), (1, 0), (1, 1), (0, 0)]]]})
