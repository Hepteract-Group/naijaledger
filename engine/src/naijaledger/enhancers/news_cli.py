"""Opt-in Punch/Vanguard news enhancer ingest (spec 0052). Not part of startup load."""

from __future__ import annotations

import argparse
import logging

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.archive.storage import create_minio_client, ensure_archive_bucket
from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.enhancers.models import EnhancerIngestResult
from naijaledger.enhancers.narrative import enqueue_enhancer_for_review
from naijaledger.enhancers.news import OUTLETS, NewsOutlet, ingest_punch_or_vanguard_article
from naijaledger.http.client import create_http_client
from naijaledger.seeds.run import apply_seed_catalog
from naijaledger.sources.service import get_source_by_url_and_format

logger = logging.getLogger(__name__)


def enqueue_news_ingest_for_review(
    connection: Connection,
    result: EnhancerIngestResult,
) -> None:
    """Enqueue human review after a successful ingest. Does not publish."""
    enhancer_id = result["enhancer_id"]
    if not result["ok"] or enhancer_id is None:
        return
    latest = connection.execute(
        text(
            """
            SELECT decision
            FROM review_decisions
            WHERE subject_type = 'story' AND subject_id = :subject_id
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        ),
        {"subject_id": enhancer_id},
    ).first()
    if latest is not None and latest.decision != "pending":
        return
    enqueue_enhancer_for_review(connection, enhancer_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Archive a Punch or Vanguard RSS leaf and one allowlisted article, "
            "then insert an enhancer_documents row. Human review is still required "
            "before any story is published. Default text policy is metadata_only."
        )
    )
    parser.add_argument("--outlet", choices=sorted(OUTLETS), required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    outlet: NewsOutlet = args.outlet
    config = OUTLETS[outlet]
    settings = load_settings()
    engine = create_db_engine(settings.database_url)
    minio_client = create_minio_client(settings)
    ensure_archive_bucket(
        minio_client,
        settings.minio_bucket,
        retention_days=settings.minio_retention_days,
    )
    with engine.begin() as connection:
        apply_seed_catalog(connection)
        source = get_source_by_url_and_format(connection, config.seed_url, "html")
        if source is None:
            print(f"news enhancer failed: seed source missing for {config.seed_url}", flush=True)
            return 1
        with create_http_client(settings, url=config.seed_url) as http_client:
            result = ingest_punch_or_vanguard_article(
                connection,
                source_id=source.id,
                outlet=outlet,
                http_client=http_client,
                minio_client=minio_client,
                bucket=settings.minio_bucket,
            )
            enqueue_news_ingest_for_review(connection, result)
    if not result["ok"]:
        print(f"news enhancer failed: {result['error']}", flush=True)
        return 1
    logger.info(
        "archived news enhancer outlet=%s enhancer_id=%s document_id=%s fetch_record_id=%s",
        outlet,
        result["enhancer_id"],
        result["document_id"],
        result["fetch_record_id"],
    )
    print(result["enhancer_id"])
    return 0


def run() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    run()
