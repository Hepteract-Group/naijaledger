"""Ops wrapper: fetch a portal HTML source then normalize_load via shared pipeline."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from naijaledger.archive.storage import create_minio_client
from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.documents.models import Document
from naijaledger.documents.service import get_document
from naijaledger.fetch.scrapling_fetch import scrapling_fetch_source
from naijaledger.finance.adamawa_projects_fetch import adamawa_projects_fetch_source
from naijaledger.finance.adapters import (
    ADAMAWA_URL,
    ANAMBRA_URL,
    BENUE_URL,
    EKITI_URL,
    KOGI_URL,
    OSUN_URL,
    SOKOTO_URL,
)
from naijaledger.finance.anambra_awarded_fetch import anambra_awarded_fetch_source
from naijaledger.finance.normalize_load import run_normalize_load_for_document
from naijaledger.http.client import create_http_client
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import list_sources

logger = logging.getLogger("naijaledger.finance.portal_load")

# Single source of truth for HTML portal leaves. Adding a key here (plus adapter
# + URL constant) auto-includes the portal in ``naijaledger-demo-load`` startup.
PORTAL_SOURCES: tuple[str, ...] = (
    "ekiti",
    "anambra",
    "osun",
    "kogi",
    "sokoto",
    "benue",
    "adamawa",
)
PortalSource = Literal["ekiti", "anambra", "osun", "kogi", "sokoto", "benue", "adamawa"]

_PORTAL_URLS: dict[PortalSource, str] = {
    "ekiti": EKITI_URL,
    "anambra": ANAMBRA_URL,
    "osun": OSUN_URL,
    "kogi": KOGI_URL,
    "sokoto": SOKOTO_URL,
    "benue": BENUE_URL,
    "adamawa": ADAMAWA_URL,
}

# Keep Literal choices and PORTAL_SOURCES aligned (tests assert this).
assert set(PORTAL_SOURCES) == set(_PORTAL_URLS)


def _latest_html_document(connection: Connection, source_id: UUID) -> Document | None:
    # Prefer Anambra derived awarded-contracts tables over any other HTML docs.
    row = connection.execute(
        text(
            """
            SELECT id
            FROM documents
            WHERE source_id = :source_id AND format = 'html'
            ORDER BY
              CASE
                WHEN meta -> 'anambra_awarded_fetch' ->> 'role'
                     = 'derived_awarded_contracts_table'
                THEN 0
                ELSE 1
              END,
              created_at DESC
            LIMIT 1
            """
        ),
        {"source_id": source_id},
    ).first()
    if row is None:
        return None
    return get_document(connection, row.id)


def find_portal_source(connection: Connection, source: PortalSource) -> SourceRecord:
    target = _PORTAL_URLS[source].rstrip("/")
    for record in list_sources(connection):
        if record.url.rstrip("/") == target:
            return record
    msg = f"{source} source not seeded: {_PORTAL_URLS[source]}"
    raise RuntimeError(msg)


def find_ekiti_source(connection: Connection) -> SourceRecord:
    return find_portal_source(connection, "ekiti")


def run_portal_vertical_slice(
    engine: Engine,
    *,
    source: PortalSource = "ekiti",
    fetch: bool = True,
    max_rows: int | None = None,
    html_path: Path | None = None,
) -> dict[str, Any]:
    """Thin ops path — prefer jobs worker in production.

    ``max_rows=None`` (default) loads the full HTML table. Pass a positive int
    only for smoke tests. Inter-portal pacing is applied by callers that loop
    multiple portals (see ``LOADER_PUBLICATION_DELAY_S``).
    """
    settings = load_settings()
    with engine.begin() as connection:
        portal = find_portal_source(connection, source)
        if portal.status != "approved":
            msg = f"{source} source {portal.id} is not approved (status={portal.status})"
            raise RuntimeError(msg)

        if fetch and html_path is None:
            minio = create_minio_client(settings)
            with create_http_client(settings) as http_client:
                if source == "anambra":
                    # DataTables AJAX / award_publication reshape — not empty shell scrapling.
                    result = anambra_awarded_fetch_source(
                        connection,
                        portal,
                        minio_client=minio,
                        bucket=settings.minio_bucket,
                        settings=settings,
                        http_client=http_client,
                        max_rows=max_rows,
                    )
                elif source == "adamawa":
                    # Paginated list cards (659 / 74 pages) — not page-1 scrapling alone.
                    result = adamawa_projects_fetch_source(
                        connection,
                        portal,
                        minio_client=minio,
                        bucket=settings.minio_bucket,
                        settings=settings,
                        http_client=http_client,
                        max_pages=None if max_rows is None else max(1, (max_rows + 8) // 9),
                    )
                else:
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
            document: Document | None = get_document(connection, result["document_id"])
        else:
            document = _latest_html_document(connection, portal.id)
        if document is None:
            msg = f"no HTML document archived for {source} source"
            raise RuntimeError(msg)

        minio = create_minio_client(settings)
        summary = run_normalize_load_for_document(
            connection,
            document.id,
            minio_client=minio,
            bucket=settings.minio_bucket,
            settings=settings,
            max_rows=max_rows,
            data_override=html_path.read_bytes() if html_path is not None else None,
        )
        return summary


def run_ekiti_vertical_slice(
    engine: Engine,
    *,
    fetch: bool = True,
    max_rows: int | None = None,
    html_path: Path | None = None,
) -> dict[str, Any]:
    return run_portal_vertical_slice(
        engine,
        source="ekiti",
        fetch=fetch,
        max_rows=max_rows,
        html_path=html_path,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Ops wrapper: portal fetch + normalize_load (prefer naijaledger-jobs). "
            "Default is full uncapped load; optional --max-rows for smoke tests."
        ),
    )
    parser.add_argument(
        "--source",
        choices=sorted(_PORTAL_URLS),
        default="ekiti",
        help="Portal leaf to load (default: ekiti)",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        help="Optional smoke-test row cap. Omit for full uncapped load.",
    )
    parser.add_argument(
        "--no-fetch",
        action="store_true",
        help="Use latest archived HTML document instead of fetching",
    )
    parser.add_argument(
        "--html-path",
        type=Path,
        help="Override archive bytes with a local HTML file (document row still required)",
    )
    return parser


def run(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO)
    args = build_parser().parse_args(argv)
    engine = create_db_engine()
    source: PortalSource = args.source
    summary = run_portal_vertical_slice(
        engine,
        source=source,
        fetch=not args.no_fetch and args.html_path is None,
        max_rows=args.max_rows,
        html_path=args.html_path,
    )
    logger.info("%s portal-load wrapper complete: %s", source, summary)
    print(summary)


if __name__ == "__main__":
    run()
