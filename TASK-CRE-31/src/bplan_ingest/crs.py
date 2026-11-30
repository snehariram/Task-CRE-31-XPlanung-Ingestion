"""CRS helpers: parse GML srsName values and decide axis order."""
from __future__ import annotations

import re

TARGET_EPSG = 25832

_PATTERNS = [
    re.compile(r"^EPSG:(\d+)$", re.I),                                   # EPSG:25832
    re.compile(r"^urn:ogc:def:crs:EPSG:[\d.]*:(\d+)$", re.I),            # urn:ogc:def:crs:EPSG::25832
    re.compile(r"^https?://www\.opengis\.net/def/crs/EPSG/\d+/(\d+)$", re.I),
    re.compile(r"^https?://www\.opengis\.net/gml/srs/epsg\.xml#(\d+)$", re.I),
]

# CRSs we accept as input. Anything else is rejected rather than guessed.
SUPPORTED_INPUT_EPSG = {25832, 25833, 4326, 4258, 31468, 31469, 3044, 3045}

# Geographic CRSs whose EPSG authority axis order is lat/lon.
_GEOGRAPHIC = {4326, 4258}


def parse_epsg(srs_name: str | None) -> int | None:
    # Return the EPSG code from a GML srsName, or None if it can't be parsed.
    if not srs_name:
        return None
    value = srs_name.strip()
    for pattern in _PATTERNS:
        match = pattern.match(value)
        if match:
            return int(match.group(1))
    return None


def coordinates_are_lat_lon(srs_name: str, epsg: int) -> bool:

    if epsg not in _GEOGRAPHIC:
        return False
    return not srs_name.strip().upper().startswith("EPSG:")
