from __future__ import annotations

import logging
import time
from typing import Iterator

import requests
from lxml import etree

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class WfsError(RuntimeError):
    pass


def _local(tag) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def inspect_page(content: bytes) -> tuple[int, str | None, str | None]:
    # Return (features in the page, exception text or None, gml:id of the first feature).

    root = etree.fromstring(content, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    if _local(root.tag) == "ExceptionReport":
        texts = [e.text.strip() for e in root.iter() if _local(e.tag) == "ExceptionText" and e.text]
        return 0, "; ".join(texts) or "ExceptionReport", None
    features = []
    for c in root:
        name = _local(c.tag)
        if name in {"member", "featureMember"}:
            features.extend(x for x in c if isinstance(x.tag, str))
        elif name == "featureMembers":
            features.extend(x for x in c if isinstance(x.tag, str))
    first_id = None
    if features:
        first_id = features[0].get("{http://www.opengis.net/gml/3.2}id") or features[0].get("{http://www.opengis.net/gml}id")
    return len(features), None, first_id


class WfsClient:
    def __init__(
        self,
        base_url: str,
        version: str = "2.0.0",
        page_size: int = 500,
        max_features: int | None = None,
        timeout: tuple[float, float] = (10.0, 60.0),
        max_retries: int = 5,
        backoff_s: float = 2.0,
        min_interval_s: float = 0.5,
        auth: tuple[str, str] | None = None,
        session: requests.Session | None = None,
        sleep=time.sleep,
        log_totals: bool = True,
    ):
        self.base_url = base_url
        self.version = version
        self.page_size = page_size
        self.max_features = max_features
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        self.min_interval_s = min_interval_s
        self.session = session or requests.Session()
        if auth:
            self.session.auth = auth
        self.session.headers.setdefault("User-Agent", "TASK-CRE-31-bplan-ingest/1.0")
        self._sleep = sleep
        self.log_totals = log_totals
        self._last_request = 0.0
        self.requests_made = 0

    def _get(self, params: dict) -> bytes:
        attempt = 0
        while True:
            wait = self.min_interval_s - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
            self._last_request = time.monotonic()
            self.requests_made += 1
            try:
                resp = self.session.get(self.base_url, params=params, timeout=self.timeout)
            except (requests.ConnectionError, requests.Timeout) as exc:
                reason = f"{type(exc).__name__}: {exc}"
                retry_after = None
            else:
                if resp.status_code == 200:
                    return resp.content
                if resp.status_code in (401, 403):
                    raise WfsError(f"HTTP {resp.status_code}: access denied - the service requires credentials (WFS_USER/WFS_PASSWORD)")
                if resp.status_code not in RETRY_STATUS:
                    raise WfsError(f"HTTP {resp.status_code} from WFS: {resp.text[:300]}")
                reason = f"HTTP {resp.status_code}"
                retry_after = resp.headers.get("Retry-After")
            attempt += 1
            if attempt > self.max_retries:
                raise WfsError(f"giving up after {self.max_retries} retries ({reason})")
            delay = float(retry_after) if retry_after and retry_after.isdigit() else self.backoff_s * 2 ** (attempt - 1)
            log.warning("WFS request failed (%s); retry %d/%d in %.1fs", reason, attempt, self.max_retries, delay)
            self._sleep(delay)

    def get_capabilities(self) -> bytes:
        return self._get({"SERVICE": "WFS", "REQUEST": "GetCapabilities", "VERSION": self.version})

    def count_features(self, typename: str) -> int | None:

        try:
            content = self._get({"SERVICE": "WFS", "VERSION": self.version, "REQUEST": "GetFeature",
                                 "TYPENAMES": typename, "RESULTTYPE": "hits"})
            matched = etree.fromstring(content).get("numberMatched")
            return int(matched) if matched and matched.isdigit() else None
        except (WfsError, etree.XMLSyntaxError):
            return None

    def iter_pages(self, typename: str, srs_name: str | None = "EPSG:25832") -> Iterator[bytes]:

        total = self.count_features(typename) if self.log_totals else None
        log.info("%s: %s features on the server", typename, total if total is not None else "unknown number of")
        start = 0
        previous_first_id = None
        while True:
            count = self.page_size
            if self.max_features is not None:
                count = min(count, self.max_features - start)
                if count <= 0:
                    return
            params = {
                "SERVICE": "WFS", "VERSION": self.version, "REQUEST": "GetFeature",
                "TYPENAMES": typename, "COUNT": count, "STARTINDEX": start,
            }
            if srs_name:
                params["SRSNAME"] = srs_name
            content = self._get(params)
            returned, exception, first_id = inspect_page(content)
            if exception:
                raise WfsError(f"WFS exception for {typename}: {exception}")
            if start > 0 and first_id is not None and first_id == previous_first_id:
                # the server ignores STARTINDEX and sent page 1 again: stop instead of looping forever
                raise WfsError(f"{typename}: server ignores STARTINDEX (same page returned twice); "
                               f"set WFS_PAGE_SIZE above the total feature count")
            previous_first_id = first_id
            log.info("fetched %s startIndex=%d returned=%d%s", typename, start, returned,
                     f" of {total}" if total is not None else "")
            yield content
            if returned < count or returned == 0:
                return
            start += returned
