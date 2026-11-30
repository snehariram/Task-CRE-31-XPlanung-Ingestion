from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


DEFAULT_WFS_URL = "https://xplan2.geodatenportal.sachsen-anhalt.de/xplansyn-wfs/services/xplansynwfs"
DEFAULT_TARGET_TABLE = "iris_staging.spatial_bplan_staging"

_STAGING_TABLE_RE = re.compile(r"^iris_staging\.[a-z_][a-z0-9_]{0,62}$")


class ConfigError(ValueError):
    pass


def assert_staging_table(table: str) -> str:
    if not _STAGING_TABLE_RE.match(table):
        raise ConfigError(
            f"Refusing to write to '{table}': target must be a table in schema iris_staging"
        )
    return table


def normalise_db_uri(uri: str) -> str:

    if uri.startswith("postgres://"):
        uri = "postgresql://" + uri[len("postgres://"):]
    if uri.startswith("postgresql://"):
        uri = "postgresql+psycopg://" + uri[len("postgresql://"):]
    return uri


def _int(name: str, default: int) -> int:
    val = os.environ.get(name)
    return int(val) if val else default


def _float(name: str, default: float) -> float:
    val = os.environ.get(name)
    return float(val) if val else default


@dataclass
class Settings:
    db_uri: str | None = None
    target_table: str = DEFAULT_TARGET_TABLE
    wfs_url: str = DEFAULT_WFS_URL
    wfs_version: str = "2.0.0"
    wfs_typenames: list[str] = field(
        default_factory=lambda: ["xplan:BP_Plan", "xplan:BP_BaugebietsTeilFlaeche"]
    )
    wfs_user: str | None = None
    wfs_password: str | None = None
    page_size: int = 1000
    max_features: int | None = None
    connect_timeout_s: float = 10.0
    read_timeout_s: float = 60.0
    max_retries: int = 5
    min_request_interval_s: float = 0.5
    source_system: str = "LSA_XPLANUNG_WFS"

    @classmethod
    def from_env(cls) -> "Settings":
        typenames = os.environ.get("WFS_TYPENAMES")
        max_features = os.environ.get("WFS_MAX_FEATURES")
        settings = cls(
            db_uri=os.environ.get("DB_URI"),
            target_table=os.environ.get("TARGET_TABLE", DEFAULT_TARGET_TABLE),
            wfs_url=os.environ.get("WFS_URL", DEFAULT_WFS_URL),
            wfs_version=os.environ.get("WFS_VERSION", "2.0.0"),
            wfs_user=os.environ.get("WFS_USER"),
            wfs_password=os.environ.get("WFS_PASSWORD"),
            page_size=_int("WFS_PAGE_SIZE", 1000),
            max_features=int(max_features) if max_features else None,
            connect_timeout_s=_float("WFS_CONNECT_TIMEOUT_S", 10.0),
            read_timeout_s=_float("WFS_READ_TIMEOUT_S", 60.0),
            max_retries=_int("WFS_MAX_RETRIES", 5),
            min_request_interval_s=_float("WFS_MIN_REQUEST_INTERVAL_S", 0.5),
        )
        if typenames:
            settings.wfs_typenames = [t.strip() for t in typenames.split(",") if t.strip()]
        assert_staging_table(settings.target_table)
        return settings

    def require_db_uri(self) -> str:
        if not self.db_uri:
            raise ConfigError("DB_URI environment variable is not set")
        return normalise_db_uri(self.db_uri)
