"""Parser tests - only need lxml."""
import pytest

from bplan_ingest.parser import ParseError, attach_plan_context, parse_document, parse_number


def _by_id(records):
    out = {}
    for r in records:
        out.setdefault(r["source_feature_id"], r)
    return out


def test_counts(fixture_bytes):
    result = parse_document(fixture_bytes)
    assert len(result.plans) == 2
    assert result.bereich_to_plan == {"GML_BER_A1": "GML_PLAN_A", "GML_BER_B1": "GML_PLAN_B"}
    assert len(result.features) == 8  # incl. one duplicate


def test_zoning_attributes(fixture_bytes):
    recs = _by_id(attach_plan_context(parse_document(fixture_bytes)))
    wa = recs["GML_TF_001"]
    assert wa["zoning_category"] == "WA"
    assert wa["land_use_specific"] == "AllgWohngebiet"
    assert (wa["grz"], wa["gfz"], wa["bmz"]) == (0.4, 0.8, None)
    assert wa["max_storeys"] == 2
    assert wa["max_height_m"] == 12.5
    assert wa["height_reference"].startswith("FH")
    assert wa["plan_number"] == "BP-MD-012"
    assert wa["legal_status"] == "InkraftGetreten"
    assert wa["is_legally_binding"] is True
    assert wa["municipality_key"] == "15003000"


def test_grz_range_and_bmz(fixture_bytes):
    recs = _by_id(attach_plan_context(parse_document(fixture_bytes)))
    mi = recs["GML_TF_002"]
    assert (mi["grz"], mi["grz_min"]) == (0.6, 0.3)  # range stored as max + min
    ge = recs["GML_TF_003"]
    assert ge["bmz"] == 6.0 and ge["zoning_category"] == "GE"
    assert ge["is_legally_binding"] is False  # plan B is only "OeffentlicheAuslegung"


def test_bad_values_are_nulled_not_invented(fixture_bytes):
    so = _by_id(attach_plan_context(parse_document(fixture_bytes)))["GML_TF_007"]
    assert so["grz"] is None                      # 1.4 is impossible -> NULL
    assert so["gfz"] == 2.0                       # German decimal comma handled
    assert so["max_height_m"] is None             # absolute (sea level) height not used
    assert so["plan_id"] is None
    joined = " ".join(so["issues"])
    assert "GRZ" in joined and "absolute" in joined and "plan not resolvable" in joined
    assert so["raw_attributes"]["GRZ"] == "1.4"   # original value kept for audit


def test_geometry_parsing(fixture_bytes):
    recs = _by_id(parse_document(fixture_bytes).features)
    assert recs["GML_TF_001"]["geometry"]["srs_name"] == "EPSG:25832"
    assert len(recs["GML_TF_002"]["geometry"]["polygons"][0]) == 2      # exterior + hole
    assert recs["GML_TF_003"]["geometry"]["srs_name"] == "EPSG:25833"   # inherited from MultiSurface
    assert recs["GML_TF_005"]["geometry"]["polygons"] == []             # empty
    assert recs["GML_TF_006"]["geometry"]["srs_name"] is None           # missing CRS


def test_wfs_exception_report():
    xml = b"""<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">
      <ows:Exception exceptionCode="InvalidParameterValue"><ows:ExceptionText>Unknown type</ows:ExceptionText>
      </ows:Exception></ows:ExceptionReport>"""
    assert parse_document(xml).exceptions == ["Unknown type"]


def test_invalid_xml():
    with pytest.raises(ParseError):
        parse_document(b"<not-closed>")


@pytest.mark.parametrize("raw,expected", [("0.4", 0.4), ("0,4", 0.4), (" 1.2 ", 1.2), (None, None)])
def test_parse_number(raw, expected):
    assert parse_number(raw) == expected
