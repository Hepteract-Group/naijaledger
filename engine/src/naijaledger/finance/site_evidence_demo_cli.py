"""Seed fixture site-evidence sightings for local demo (#278 / spec 0054)."""

from __future__ import annotations

import argparse
import logging
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.finance.site_evidence_upload import seed_fixture_sightings

logger = logging.getLogger(__name__)


def _pick_award_id(connection: Connection, explicit: UUID | None) -> UUID:
    if explicit is not None:
        return explicit
    row = connection.execute(
        text("SELECT id FROM awards ORDER BY created_at ASC, id ASC LIMIT 1")
    ).first()
    if row is None:
        raise SystemExit("no awards in database — load finance data first")
    return UUID(str(row.id))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Seed 3 synthetic published site-evidence sightings (fixture demo)."
    )
    parser.add_argument(
        "--award-id",
        type=UUID,
        default=None,
        help="Award to pin + attach sightings (default: oldest award)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    settings = load_settings()
    engine = create_db_engine(settings.database_url)
    with engine.begin() as connection:
        award_id = _pick_award_id(connection, args.award_id)
        ids = seed_fixture_sightings(connection, award_id=award_id)
        logger.info("seeded %s fixture sightings on award %s", len(ids), award_id)
        for evidence_id in ids:
            print(evidence_id)
    return 0


def run() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    run()
