"""Integration test against PostGIS. Runs only when DB_URI is set (docker compose)."""
import os
import uuid

import pytest

pytest.importorskip("shapely")
pytest.importorskip("sqlalchemy")

from sqlalchemy import text  # noqa: E402

from bplan_ingest.config import Settings, normalise_db_uri  # noqa: E402
from bplan_ingest.loader import make_engine  # noqa: E402
from bplan_ingest.pipeline import run  # noqa: E402

pytestmark = pytest.mark.skipif(not os.environ.get("DB_URI"), reason="DB_URI not set")


@pytest.fixture
def test_table(monkeypatch):
    table = f"iris_staging.test_bplan_{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("TARGET_TABLE", table)
    yield table
    engine = make_engine(normalise_db_uri(os.environ["DB_URI"]))
    with engine.begin() as conn:
        conn.execute(text(f"DROP TABLE IF EXISTS {table}, {table}_rejects"))


def _count(table):
    engine = make_engine(normalise_db_uri(os.environ["DB_URI"]))
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_load_is_idempotent(test_table, fixture_path, tmp_path):
    first = run(Settings.from_env(), input_files=[fixture_path], init_schema=True)
    assert (first["inserted"], first["updated"], first["unchanged"], first["failed"]) == (5, 0, 0, 0)
    assert _count(test_table) == 5

    second = run(Settings.from_env(), input_files=[fixture_path], init_schema=True)
    assert (second["inserted"], second["updated"], second["unchanged"]) == (0, 0, 5)
    assert _count(test_table) == 5

    changed = tmp_path / "changed.xml"
    changed.write_bytes(fixture_path.read_bytes().replace(b"<xplan:GRZ>0.4</xplan:GRZ>", b"<xplan:GRZ>0.45</xplan:GRZ>"))
    third = run(Settings.from_env(), input_files=[changed])
    assert (third["inserted"], third["updated"], third["unchanged"]) == (0, 1, 4)
    assert _count(test_table) == 5


def test_postgis_view_of_data(test_table, fixture_path):
    run(Settings.from_env(), input_files=[fixture_path], init_schema=True)
    engine = make_engine(normalise_db_uri(os.environ["DB_URI"]))
    with engine.connect() as conn:
        srids = conn.execute(text(f"SELECT DISTINCT ST_SRID(geom) FROM {test_table}")).scalars().all()
        invalid = conn.execute(text(f"SELECT count(*) FROM {test_table} WHERE NOT ST_IsValid(geom)")).scalar_one()
        rejects = conn.execute(text(f"SELECT count(*) FROM {test_table}_rejects")).scalar_one()
    assert srids == [25832]
    assert invalid == 0
    assert rejects == 2
