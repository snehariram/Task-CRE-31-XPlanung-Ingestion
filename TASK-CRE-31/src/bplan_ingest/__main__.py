from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import ConfigError, Settings
from .pipeline import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bplan_ingest", description="TASK-CRE-31 XPlanung B-Plan ingest")

    parser.add_argument("--input", nargs="+", type=Path,
                    help="XPlanGML / WFS response file(s). Omit to read from the live WFS (WFS_URL).")

    parser.add_argument("--dry-run", action="store_true", help="parse and validate only, no DB writes")

    parser.add_argument("--init-schema", action="store_true", help="apply sql/001_create_staging_tables.sql first")

    parser.add_argument("--output-sample", type=Path, help="write transformed rows as JSON lines")

    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)

    logging.basicConfig(level=args.log_level.upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("bplan_ingest")
    try:
        settings = Settings.from_env()
        summary = run(settings, input_files=args.input, dry_run=args.dry_run,
                      init_schema=args.init_schema, output_sample=args.output_sample)
    except ConfigError as err:
        log.error("configuration error: %s", err)
        return 2
    except Exception as err:  # noqa: BLE001 - top-level: log and return non-zero
        log.exception("ingest failed: %s", err)
        return 1

    return 0 if summary.get("failed", 0) == 0 else 3


if __name__ == "__main__":
    sys.exit(main())
