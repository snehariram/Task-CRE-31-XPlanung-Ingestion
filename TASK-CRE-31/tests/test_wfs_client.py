"""WFS client tests with a fake HTTP session (no network)."""
import pytest
import requests

from bplan_ingest.wfs_client import WfsClient, WfsError


def page(n: int, start: int = 0, number_returned: str | None = None) -> bytes:
    members = "".join(f'<wfs:member><!--c--><x:F gml:id="f{start + i}"/></wfs:member>' for i in range(n))
    nr = number_returned if number_returned is not None else str(n)
    return (f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
            f'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:x="urn:x" '
            f'numberReturned="{nr}">{members}</wfs:FeatureCollection>').encode()


class FakeResponse:
    def __init__(self, status=200, content=b"", headers=None):
        self.status_code, self.content, self.headers = status, content, headers or {}
        self.text = content.decode(errors="replace")


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls, self.headers, self.auth = list(responses), [], {}, None

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params or {}))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def client(responses, **kw):
    session = FakeSession(responses)
    sleeps = []
    c = WfsClient("https://example.test/wfs", page_size=2, session=session,
                  min_interval_s=0, sleep=sleeps.append, log_totals=False, **kw)
    return c, session, sleeps


def test_paging_stops_on_short_page():
    c, s, _ = client([FakeResponse(content=page(2, 0)), FakeResponse(content=page(2, 2)), FakeResponse(content=page(1, 4))])
    pages = list(c.iter_pages("xplan:BP_BaugebietsTeilFlaeche"))
    assert len(pages) == 3
    assert [call["STARTINDEX"] for call in s.calls] == [0, 2, 4]
    assert all(call["SRSNAME"] == "EPSG:25832" for call in s.calls)


def test_max_features_limits_requests():
    c, s, _ = client([FakeResponse(content=page(2, 0)), FakeResponse(content=page(1, 2))], max_features=3)
    list(c.iter_pages("t"))
    assert [call["COUNT"] for call in s.calls] == [2, 1]


def test_retry_on_timeout_and_429_honours_retry_after():
    c, s, sleeps = client([requests.Timeout("slow"), FakeResponse(429, headers={"Retry-After": "7"}),
                           FakeResponse(content=page(1))])
    assert len(list(c.iter_pages("t"))) == 1
    assert sleeps == [2.0, 7.0]  # exponential backoff, then server's Retry-After


def test_gives_up_after_max_retries():
    c, _, _ = client([FakeResponse(503)] * 4, max_retries=3)
    with pytest.raises(WfsError, match="giving up"):
        list(c.iter_pages("t"))


def test_auth_error_is_explicit():
    c, _, _ = client([FakeResponse(401)])
    with pytest.raises(WfsError, match="credentials"):
        list(c.iter_pages("t"))


def test_exception_report_raises():
    xml = (b'<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Exception>'
           b'<ows:ExceptionText>Feature type unknown</ows:ExceptionText></ows:Exception></ows:ExceptionReport>')
    c, _, _ = client([FakeResponse(content=xml)])
    with pytest.raises(WfsError, match="Feature type unknown"):
        list(c.iter_pages("t"))


def test_number_returned_zero_is_ignored():
    # deegree / XPlanSyn servers send numberReturned="0" on full pages
    c, s, _ = client([FakeResponse(content=page(2, 0, "0")), FakeResponse(content=page(2, 2, "0")),
                      FakeResponse(content=page(0, 4, "0"))])
    assert len(list(c.iter_pages("t"))) == 3
    assert [call["STARTINDEX"] for call in s.calls] == [0, 2, 4]


def test_server_ignoring_startindex_does_not_loop_forever():
    c, _, _ = client([FakeResponse(content=page(2, 0)), FakeResponse(content=page(2, 0))])
    with pytest.raises(WfsError, match="ignores STARTINDEX"):
        list(c.iter_pages("t"))


def test_hits_count_is_logged():
    hits = b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="23522" numberReturned="0"/>'
    session = FakeSession([FakeResponse(content=hits), FakeResponse(content=page(1, 0))])
    c = WfsClient("https://example.test/wfs", page_size=2, session=session, min_interval_s=0, sleep=lambda s: None)
    assert c.count_features("t") == 23522
