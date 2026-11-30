"""Parser tests for the XPlanSyn format of the Saxony-Anhalt WFS (only need lxml)."""
from pathlib import Path

import pytest

from bplan_ingest.parser import attach_plan_context, bracket_items, parse_document

FIXTURE = Path(__file__).parent / "fixtures" / "lsa_xplansyn_wfs_sample.xml"


@pytest.fixture
def records():
    recs = attach_plan_context(parse_document(FIXTURE.read_bytes()))
    return {r["source_feature_id"]: r for r in recs}


def test_all_features_have_geometry_despite_xml_comments(records):
    assert set(records) == {"SYN_TF_1", "SYN_TF_2", "SYN_TF_3"}
    for r in records.values():
        assert r["geometry"]["polygons"], r["source_feature_id"]
        assert r["geometry"]["srs_name"] == "EPSG:25832"
        assert "error" not in r["geometry"]


def test_plan_joined_by_xplan_mgr_id(records):
    r = records["SYN_TF_2"]
    assert r["plan_number"] == "Bernburg_BP_099"
    assert r["legal_status"] == "InkraftGetreten" and r["is_legally_binding"] is True
    assert r["in_force_date"] == "2012-03-15"
    assert r["municipality_name"] == "Bernburg (Saale)"
    assert r["municipality_key"] == "15089030"


def test_feature_status_is_not_confused_with_plan_status(records):
    # the feature's own <rechtsstand>1000 Geplant</rechtsstand> must not override the plan's 4000
    assert records["SYN_TF_1"]["legal_status_code"] == "4000"


def test_zoning_values(records):
    ge, wa = records["SYN_TF_1"], records["SYN_TF_2"]
    assert (ge["zoning_category"], ge["grz"], ge["bmz"]) == ("GE", 0.8, 10.0)
    assert (wa["zoning_category"], wa["grz"], wa["gfz"], wa["max_storeys"]) == ("WA", 0.4, 0.8, 2)


def test_flattened_heights(records):
    assert records["SYN_TF_2"]["max_height_m"] == 9.5            # largest building height (FH > TH)
    assert records["SYN_TF_2"]["height_reference"] == "FH above relativGelaendeoberkante"
    assert records["SYN_TF_1"]["max_height_m"] is None           # absolutNHN = sea level
    assert any("absolute" in i for i in records["SYN_TF_1"]["issues"])
    tf3 = " ".join(records["SYN_TF_3"]["issues"])
    assert records["SYN_TF_3"]["max_height_m"] is None
    assert "non-standard reference" in tf3 and "'EFH'" in tf3


def test_missing_plan_falls_back_to_feature_fields(records):
    r = records["SYN_TF_3"]
    assert r["plan_id"] is None
    assert r["plan_name"] == "Altstadt_150890030030_Bernburg_BP_100"
    assert r["legal_status"] == "Satzung" and r["is_legally_binding"] is False
    assert any("BP_Plan record not loaded" in i for i in r["issues"])


def test_implausible_grz_is_nulled(records):
    assert records["SYN_TF_3"]["grz"] is None
    assert records["SYN_TF_3"]["raw_attributes"]["GRZ"] == "5"


def test_bracket_items():
    assert bracket_items("[A: 1|B: x y][C: 2]") == [{"A": "1", "B": "x y"}, {"C": "2"}]
    assert bracket_items(None) == []
