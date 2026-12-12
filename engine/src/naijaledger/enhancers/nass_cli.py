"""Opt-in NASS Senate/House enhancer ingest (spec 0053). Not part of startup load."""

from __future__ import annotations

import argparse
import logging
import time
from typing import Literal

from naijaledger.archive.storage import create_minio_client, ensure_archive_bucket
from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.enhancers.nass import fetch_nass_enhancer_source
from naijaledger.http.client import create_http_client
from naijaledger.seeds.run import apply_seed_catalog
from naijaledger.sources.service import get_source_by_url_and_format
from naijaledger.sources.types import SourceFormat

logger = logging.getLogger(__name__)

NassChamber = Literal["senate", "house"]

CHAMBER_LEAVES: dict[NassChamber, tuple[str, SourceFormat]] = {
    "senate": ("https://nass.gov.ng/documents/download/11040", "pdf"),
    "house": ("https://nass.gov.ng/documents/download/11165", "pdf"),
}

# Pace successive chamber fetches. Pacing is not a row cap.
DEFAULT_PACE_SECONDS = 12.0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Archive a cited NASS Senate or House PDF, insert an enhancer row, "
            "and enqueue human review. Does not publish stories."
        )
    )
    parser.add_argument(
        "--chamber",
        choices=["senate", "house", "both"],
        required=True,
    )
    parser.add_argument(
        "--pace-seconds",
        type=float,
        default=DEFAULT_PACE_SECONDS,
        help="Delay between chamber fetches when --chamber=both.",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    chambers: tuple[NassChamber, ...]
    match args.chamber:
        case "both":
            chambers = ("senate", "house")
        case "senate":
            chambers = ("senate",)
        case "house":
            chambers = ("house",)
        case _:
            parser.error(f"unknown chamber {args.chamber}")
            raise AssertionError("parser.error should exit")

    settings = load_settings()
    engine = create_db_engine(settings.database_url)
    minio_client = create_minio_client(settings)
    ensure_archive_bucket(
        minio_client,
        settings.minio_bucket,
        retention_days=settings.minio_retention_days,
    )

    failed = False
    for index, chamber in enumerate(chambers):
        if index > 0 and args.pace_seconds > 0:
            time.sleep(args.pace_seconds)
        chamber_key: NassChamber
        match chamber:
            case "senate":
                chamber_key = "senate"
            case "house":
                chamber_key = "house"
            case _:
                print(f"nass enhancer failed: unknown chamber {chamber}", flush=True)
                failed = True
                continue
        url, source_format = CHAMBER_LEAVES[chamber_key]
        with engine.begin() as connection:
            apply_seed_catalog(connection)
            source = get_source_by_url_and_format(connection, url, source_format)
            if source is None:
                print(f"nass enhancer failed: seed source missing for {url}", flush=True)
                failed = True
                continue
            with create_http_client(settings, url=url) as http_client:
                try:
                    result = fetch_nass_enhancer_source(
                        connection,
                        source,
                        http_client=http_client,
                        minio_client=minio_client,
                        bucket=settings.minio_bucket,
                    )
                except ValueError as exc:
                    print(f"nass enhancer failed ({chamber}): {exc}", flush=True)
                    failed = True
                    continue
        if not result["ok"]:
            print(f"nass enhancer failed ({chamber}): fetch was not ok", flush=True)
            failed = True
            continue
        logger.info(
            "archived nass enhancer chamber=%s document_id=%s fetch_record_id=%s",
            chamber,
            result["document_id"],
            result["fetch_record_id"],
        )
        print(result["document_id"])
    return 1 if failed else 0


def run() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    run()
