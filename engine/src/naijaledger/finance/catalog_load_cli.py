"""Ops CLI: catalog sources (Lagos / Jigawa / Budget Office) → child normalize_load.

Fetches the catalog HTML (which discovers children via link discovery), then runs
``normalize_load`` on allowlisted archived child documents. Product default is
uncapped. Specs 0045 / 0046 / 0037.
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from dataclasses import dataclass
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
from naijaledger.finance.adapters import (
    BUDGET_OFFICE_URL,
    JIGAWA_URL,
    LAGOS_URL,
    adapter_for_source,
)
from naijaledger.finance.award_registers import (
    is_budget_appropriation_candidate,
    is_jigawa_award_xlsx_url,
    is_lagos_award_register_url,
)
from naijaledger.finance.loader_pacing import pace_between_publications, pacing_from_settings
from naijaledger.finance.normalize_load import run_normalize_load_for_document
from naijaledger.http.client import create_http_client
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import list_sources
from naijaledger.sources.types import SourceFormat

logger = logging.getLogger("naijaledger.finance.catalog_load")

CatalogSource = Literal["lagos", "jigawa", "budget"]

CATALOG_SOURCES: tuple[str, ...] = ("lagos", "jigawa", "budget")

AllowlistFn = Callable[[str, str | None], bool]


@dataclass(frozen=True, slots=True)
class CatalogSpec:
    url: str
    formats: frozenset[SourceFormat]
    allowlist: AllowlistFn
    summary: str


def _lagos_allow(url: str, _title: str | None) -> bool:
    return is_lagos_award_register_url(url)


def _jigawa_allow(url: str, _title: str | None) -> bool:
    return is_jigawa_award_xlsx_url(url)


def _budget_allow(url: str, title: str | None) -> bool:
    return is_budget_appropriation_candidate(title=title, url=url)


_CATALOG_SPECS: dict[CatalogSource, CatalogSpec] = {
    "lagos": CatalogSpec(
        url=LAGOS_URL,
        formats=frozenset({"pdf"}),
        allowlist=_lagos_allow,
        summary="Lagos award-register PDFs (spec 0045)",
    ),
    "jigawa": CatalogSpec(
        url=JIGAWA_URL,
        formats=frozenset({"xlsx"}),
        allowlist=_jigawa_allow,
        summary="Jigawa contract-report XLSX (spec 0046)",
    ),
    "budget": CatalogSpec(
        url=BUDGET_OFFICE_URL,
        formats=frozenset({"pdf"}),
        allowlist=_budget_allow,
        summary="Budget Office appropriation PDFs (spec 0037)",
    ),
}

assert set(CATALOG_SOURCES) == set(_CATALOG_SPECS)


def find_catalog_source(connection: Connection, source: CatalogSource) -> SourceRecord:
    target = _CATALOG_SPECS[source].url.rstrip("/")
    for record in list_sources(connection):
        if record.url.rstrip("/") == target:
            return record
    msg = f"{source} catalog source not seeded: {_CATALOG_SPECS[source].url}"
    raise RuntimeError(msg)


def _child_document_candidates(
    connection: Connection,
    *,
    source_id: UUID,
    formats: frozenset[SourceFormat],
) -> list[tuple[Document, str]]:
    """Return (document, fetch_url) for archived children in allowlist formats."""
    rows = connection.execute(
        text(
            """
            SELECT d.id AS document_id, fr.url AS fetch_url, d.format AS format
            FROM documents d
            JOIN fetch_records fr ON fr.id = d.first_fetch_id
            WHERE d.source_id = :source_id
              AND fr.ok = true
            ORDER BY d.created_at ASC
            """
        ),
        {"source_id": source_id},
    ).mappings()
    out: list[tuple[Document, str]] = []
    for row in rows:
        if str(row["format"]) not in formats:
            continue
        document = get_document(connection, row["document_id"])
        out.append((document, str(row["fetch_url"])))
    return out


def run_catalog_load(
    engine: Engine,
    *,
    source: CatalogSource,
    fetch: bool = True,
    max_rows: int | None = None,
    max_documents: int | None = None,
) -> dict[str, Any]:
    """Fetch catalog (optional) then normalize allowlisted child documents."""
    settings = load_settings()
    pacing = pacing_from_settings(settings)
    spec = _CATALOG_SPECS[source]
    loaded: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    with engine.begin() as connection:
        catalog = find_catalog_source(connection, source)
        if catalog.status != "approved":
            msg = f"{source} source {catalog.id} is not approved (status={catalog.status})"
            raise RuntimeError(msg)

        if fetch:
            minio = create_minio_client(settings)
            with create_http_client(settings) as http_client:
                result = scrapling_fetch_source(
                    connection,
                    catalog,
                    minio_client=minio,
                    bucket=settings.minio_bucket,
                    settings=settings,
                    http_client=http_client,
                )
            if not result["ok"]:
                msg = f"{source} catalog fetch failed: {result}"
                raise RuntimeError(msg)

        candidates = _child_document_candidates(
            connection,
            source_id=catalog.id,
            formats=spec.formats,
        )
        selected: list[tuple[Document, str]] = []
        for document, fetch_url in candidates:
            if not spec.allowlist(fetch_url, document.title):
                skipped.append(
                    {
                        "document_id": str(document.id),
                        "url": fetch_url,
                        "reason": "allowlist_miss",
                    }
                )
                continue
            adapter = adapter_for_source(
                source_url=catalog.url,
                document_format=document.format,
            )
            if adapter is None:
                skipped.append(
                    {
                        "document_id": str(document.id),
                        "url": fetch_url,
                        "reason": "no_adapter",
                    }
                )
                continue
            selected.append((document, fetch_url))

        if max_documents is not None:
            selected = selected[: max(0, max_documents)]

        minio = create_minio_client(settings)
        for index, (document, fetch_url) in enumerate(selected):
            if index > 0:
                pace_between_publications(pacing)
            summary = run_normalize_load_for_document(
                connection,
                document.id,
                minio_client=minio,
                bucket=settings.minio_bucket,
                settings=settings,
                max_rows=max_rows,
            )
            loaded.append(
                {
                    "document_id": str(document.id),
                    "url": fetch_url,
                    "title": document.title,
                    **summary,
                }
            )

    return {
        "source": source,
        "catalog_url": spec.url,
        "documents_loaded": len(loaded),
        "documents_skipped": len(skipped),
        "loaded": loaded,
        "skipped": skipped,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Catalog fetch + allowlisted child normalize_load "
            "(Lagos PDF / Jigawa XLSX / Budget Office PDF). "
            "Default uncapped; optional --max-rows / --max-documents for smoke tests."
        ),
    )
    parser.add_argument(
        "--source",
        choices=sorted(_CATALOG_SPECS),
        required=True,
        help="Catalog leaf to load",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        help="Optional per-document row cap (smoke). Omit for full load.",
    )
    parser.add_argument(
        "--max-documents",
        type=int,
        default=None,
        help="Optional cap on child documents processed (smoke).",
    )
    parser.add_argument(
        "--no-fetch",
        action="store_true",
        help="Skip catalog fetch; normalize already-archived allowlisted children",
    )
    return parser


def run(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO)
    args = build_parser().parse_args(argv)
    engine = create_db_engine()
    source: CatalogSource = args.source
    summary = run_catalog_load(
        engine,
        source=source,
        fetch=not args.no_fetch,
        max_rows=args.max_rows,
        max_documents=args.max_documents,
    )
    logger.info("%s catalog-load complete: %s", source, summary)
    print(
        f"source={summary['source']}\t"
        f"loaded={summary['documents_loaded']}\t"
        f"skipped={summary['documents_skipped']}"
    )
    for item in summary["loaded"]:
        print(
            f"  doc={item['document_id']}\tskipped={item.get('skipped')}\ttitle={item.get('title')}"
        )


if __name__ == "__main__":
    run()
