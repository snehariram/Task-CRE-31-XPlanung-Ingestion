import pytest

from bplan_ingest.config import ConfigError, Settings, assert_staging_table, normalise_db_uri
from bplan_ingest.crs import coordinates_are_lat_lon, parse_epsg


@pytest.mark.parametrize("srs,epsg", [
    ("EPSG:25832", 25832),
    ("urn:ogc:def:crs:EPSG::25833", 25833),
    ("urn:ogc:def:crs:EPSG:6.18:4326", 4326),
    ("http://www.opengis.net/def/crs/EPSG/0/25832", 25832),
    ("http://www.opengis.net/gml/srs/epsg.xml#4258", 4258),
    ("CRS:84", None),
    (None, None),
])
def test_parse_epsg(srs, epsg):
    assert parse_epsg(srs) == epsg


def test_axis_order():
    assert coordinates_are_lat_lon("urn:ogc:def:crs:EPSG::4326", 4326) is True
    assert coordinates_are_lat_lon("EPSG:4326", 4326) is False
    assert coordinates_are_lat_lon("urn:ogc:def:crs:EPSG::25832", 25832) is False


@pytest.mark.parametrize("table", ["iris_core.spatial_bplan", "public.x", "iris_staging", "iris_staging.x;drop table y"])
def test_staging_guard_blocks_non_staging(table):
    with pytest.raises(ConfigError):
        assert_staging_table(table)


def test_staging_guard_allows_staging():
    assert assert_staging_table("iris_staging.spatial_bplan_staging")


def test_env_guard(monkeypatch):
    monkeypatch.setenv("TARGET_TABLE", "iris_core.spatial_bplan")
    with pytest.raises(ConfigError):
        Settings.from_env()


def test_db_uri_required(monkeypatch):
    monkeypatch.delenv("DB_URI", raising=False)
    with pytest.raises(ConfigError):
        Settings.from_env().require_db_uri()


def test_normalise_db_uri():
    assert normalise_db_uri("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalise_db_uri("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
