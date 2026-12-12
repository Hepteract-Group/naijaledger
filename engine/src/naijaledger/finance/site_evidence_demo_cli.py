"""Seed fixture site-evidence sightings for local demo (#278 / spec 0054)."""

from __future__ import annotations

import argparse
import logging
from uuid import UUID

from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.finance.site_evidence_upload import (
    SiteEvidenceUploadError,
    seed_fixture_sightings,
)

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Seed up to 3 synthetic published site-evidence sightings (opt-in fixture). "
            "Requires --award-id for an award that already has a place pin. "
            "Never invents coordinates."
        )
    )
    parser.add_argument(
        "--award-id",
        type=UUID,
        required=True,
        help="Award that already has place_lat/place_lng set",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    settings = load_settings()
    engine = create_db_engine(settings.database_url)
    with engine.begin() as connection:
        try:
            ids = seed_fixture_sightings(connection, award_id=args.award_id)
        except SiteEvidenceUploadError as exc:
            print(f"site-evidence-demo failed: {exc}", flush=True)
            return 1
        logger.info("seeded/kept %s fixture sightings on award %s", len(ids), args.award_id)
        for evidence_id in ids:
            print(evidence_id)
    return 0


def run() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    run()
