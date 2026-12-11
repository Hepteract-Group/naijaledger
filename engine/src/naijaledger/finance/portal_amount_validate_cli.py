"""CLI: bounded portal HTML amounts vs Postgres kobo (exit 1 on mismatch)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from naijaledger.archive.storage import create_minio_client, fetch_raw_bytes
from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.documents.models import Document
from naijaledger.documents.service import get_document
from naijaledger.fetch.scrapling_fetch import scrapling_fetch_source
from naijaledger.finance.portal_amount_validate import (
    report_to_dict,
    validate_portal_html_against_db,
)
from naijaledger.finance.portal_load_cli import PortalSource, find_portal_source
from naijaledger.http.client import create_http_client

logger = logging.getLogger("naijaledger.finance.portal_amount_validate")


def _latest_html_document(connection: Connection, source_id: UUID) -> Document | None:
    row = connection.execute(
        text(
            """
            SELECT id
            FROM documents
            WHERE source_id = :source_id AND format = 'html'
            ORDER BY created_at DESC
            LIMIT 1
            """
        ),
        {"source_id": source_id},
    ).first()
    if row is None:
        return None
    return get_document(connection, row.id)


def load_portal_html(
    engine: Engine,
    *,
    source: PortalSource,
    html_path: Path | None,
    fetch: bool,
) -> bytes:
    if html_path is not None:
        return html_path.read_bytes()

    settings = load_settings()
    with engine.begin() as connection:
        portal = find_portal_source(connection, source)
        if fetch:
            minio = create_minio_client(settings)
            with create_http_client(settings) as http_client:
                result = scrapling_fetch_source(
                    connection,
                    portal,
                    minio_client=minio,
                    bucket=settings.minio_bucket,
                    settings=settings,
                    http_client=http_client,
                )
            if not result["ok"] or result["document_id"] is None:
                msg = f"{source} fetch failed: {result}"
                raise RuntimeError(msg)

        document = _latest_html_document(connection, portal.id)
        if document is None or not document.archive_key:
            msg = (
                f"No archived HTML for {source}. "
                "Run portal-load first, pass --html PATH, or use --fetch."
            )
            raise RuntimeError(msg)
        minio = create_minio_client(settings)
        return fetch_raw_bytes(minio, settings.minio_bucket, document.archive_key)


def run_validation(
    *,
    source: PortalSource = "ekiti",
    max_rows: int = 50,
    html_path: Path | None = None,
    fetch: bool = False,
    database_url: str | None = None,
) -> dict[str, object]:
    engine = create_db_engine(database_url)
    html = load_portal_html(engine, source=source, html_path=html_path, fetch=fetch)
    with engine.connect() as connection:
        report = validate_portal_html_against_db(connection, html, source=source, max_rows=max_rows)
    return report_to_dict(report)


def run(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description=(
            "Compare bounded portal HTML amounts to Postgres kobo. "
            "Expects DB = portal_naira × 100. Exit 1 on mismatch."
        )
    )
    parser.add_argument(
        "--source",
        choices=("ekiti", "anambra", "osun"),
        default="ekiti",
        help="Portal leaf (default: ekiti)",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=50,
        help="Max portal rows to compare (default: 50)",
    )
    parser.add_argument(
        "--html",
        type=Path,
        default=None,
        help="Use local HTML file instead of MinIO archive (deterministic)",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch live portal into archive before comparing",
    )
    args = parser.parse_args(argv)
    summary = run_validation(
        source=args.source,
        max_rows=args.max_rows,
        html_path=args.html,
        fetch=args.fetch,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    if not summary["ok"]:
        logger.error(
            "portal amount validation failed: %s mismatch(es)",
            summary["mismatch_count"],
        )
        sys.exit(1)
    logger.info(
        "portal amount validation ok: compared=%s missing_in_db=%s",
        summary["compared"],
        summary["missing_in_db"],
    )


if __name__ == "__main__":
    run()
