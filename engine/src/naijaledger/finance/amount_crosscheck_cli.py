"""CLI: cross-check DB award amounts against archived / local portal HTML."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from naijaledger.archive.storage import create_minio_client, fetch_raw_bytes
from naijaledger.config import load_settings
from naijaledger.db.connection import create_db_engine
from naijaledger.finance.amount_crosscheck import (
    PORTAL_URLS,
    CrosscheckSummary,
    DbAwardAmount,
    PortalKind,
    RowComparison,
    compare_amounts,
    exit_code_for_summary,
    find_supplier,
    portal_naira_by_ocid,
    summary_to_dict,
)
from naijaledger.sources.service import list_sources

logger = logging.getLogger("naijaledger.finance.amount_crosscheck")


def _find_portal_source_id(connection: Connection, portal: PortalKind) -> UUID:
    target = PORTAL_URLS[portal].rstrip("/")
    for record in list_sources(connection):
        if record.url.rstrip("/") == target:
            return record.id
    msg = f"{portal} source not seeded: {PORTAL_URLS[portal]}"
    raise RuntimeError(msg)


def _latest_html_archive_key(connection: Connection, source_id: UUID) -> str:
    row = connection.execute(
        text(
            """
            SELECT archive_key
            FROM documents
            WHERE source_id = :source_id AND format = 'html'
            ORDER BY created_at DESC
            LIMIT 1
            """
        ),
        {"source_id": source_id},
    ).first()
    if row is None:
        msg = f"no HTML document archived for source {source_id}"
        raise RuntimeError(msg)
    return str(row.archive_key)


def load_db_award_amounts(
    connection: Connection,
    *,
    state_code: str | None = None,
    limit: int | None = None,
) -> list[DbAwardAmount]:
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if state_code:
        clauses.append("t.state_code = :state_code")
        params["state_code"] = state_code
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    limit_sql = ""
    if limit is not None:
        limit_sql = "LIMIT :limit"
        params["limit"] = limit
    rows = connection.execute(
        text(
            f"""
            SELECT t.ocid,
                   a.value_amount AS award_kobo,
                   p.canonical_name AS supplier_name,
                   t.title,
                   t.state_code
            FROM awards a
            JOIN tenders t ON t.id = a.tender_id
            JOIN parties p ON p.id = a.supplier_id
            {where}
            ORDER BY t.ocid
            {limit_sql}
            """
        ),
        params,
    ).mappings()
    return [
        DbAwardAmount(
            ocid=str(row["ocid"]),
            award_kobo=int(row["award_kobo"]) if row["award_kobo"] is not None else None,
            supplier_name=str(row["supplier_name"]),
            title=str(row["title"] or ""),
            state_code=str(row["state_code"]) if row["state_code"] is not None else None,
        )
        for row in rows
    ]


def load_portal_html(
    engine: Engine,
    *,
    portal: PortalKind,
    html_path: Path | None,
) -> bytes:
    if html_path is not None:
        return html_path.read_bytes()
    settings = load_settings()
    with engine.begin() as connection:
        source_id = _find_portal_source_id(connection, portal)
        archive_key = _latest_html_archive_key(connection, source_id)
    client = create_minio_client(settings)
    return fetch_raw_bytes(client, settings.minio_bucket, archive_key)


def _default_state(portal: PortalKind) -> str:
    return {"ekiti": "EK", "anambra": "AN", "osun": "OS"}[portal]


def run_crosscheck(
    engine: Engine,
    *,
    portal: PortalKind,
    html_path: Path | None = None,
    state_code: str | None = None,
    limit: int | None = None,
    supplier: str | None = None,
) -> tuple[CrosscheckSummary, list[RowComparison], list[RowComparison]]:
    html = load_portal_html(engine, portal=portal, html_path=html_path)
    portal_amounts = portal_naira_by_ocid(html, portal)
    with engine.begin() as connection:
        db_rows = load_db_award_amounts(
            connection,
            state_code=state_code or _default_state(portal),
            limit=limit,
        )
    comparisons, summary = compare_amounts(db_rows, portal_amounts, portal=portal)
    highlighted = find_supplier(comparisons, supplier) if supplier else []
    return summary, comparisons, highlighted


def _print_human(
    summary: CrosscheckSummary,
    comparisons: list[RowComparison],
    highlighted: list[RowComparison],
) -> None:
    print("=== portal amount crosscheck ===")
    for key, value in summary_to_dict(summary).items():
        print(f"{key}: {value}")
    print()
    print(
        "Buckets:\n"
        "  exact_kobo = integrity OK (db_kobo == amount_to_kobo(portal_naira)). "
        "A naive db/portal ratio ≈100 here is expected (kobo vs naira), not a failure.\n"
        "  naive_100x = NOT an exact amount_to_kobo match, but db/portal≈100 "
        "(near-miss / off-by-one) — treated as an amount mismatch.\n"
        "  other_ratio = amount integrity mismatch.\n"
        "  missing_portal = OCID in DB but not in this HTML sample "
        "(common when HTML is capped); reported, does not fail the run.\n"
        "  portal_null / db_null = unparseable or absent amount; reported, not hard-fail."
    )
    print(
        "display_raw_kobo_as_ngn_would_be_100x = count of exact_kobo rows that would "
        "look ~100× inflated if a UI labeled raw kobo as NGN (display bug, not ETL)."
    )
    if highlighted:
        print()
        print(f"--- supplier/title matches ({len(highlighted)}) ---")
        for row in highlighted:
            print(
                f"{row.ocid} | {row.supplier_name} | portal_naira={row.portal_naira} "
                f"| db_kobo={row.db_kobo} | expected_kobo={row.expected_kobo} "
                f"| naive_ratio={row.naive_ratio} | bucket={row.bucket}"
            )
    others = [row for row in comparisons if row.bucket == "other_ratio"]
    if others:
        print()
        print(f"--- other_ratio samples (up to 20 of {len(others)}) ---")
        for row in others[:20]:
            print(
                f"{row.ocid} | portal={row.portal_naira} db={row.db_kobo} "
                f"ratio={row.naive_ratio} | {row.supplier_name}"
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Deterministic cross-check of DB award amounts (kobo) vs portal HTML "
            "(naira). Prefer archived HTML; optional --html-path override."
        ),
    )
    parser.add_argument(
        "--portal",
        choices=sorted(PORTAL_URLS),
        default="ekiti",
        help="Which HTML portal parser to use (default: ekiti)",
    )
    parser.add_argument(
        "--html-path",
        type=Path,
        help="Local HTML file instead of latest MinIO archive for the portal source",
    )
    parser.add_argument(
        "--state-code",
        help="Filter DB awards by tenders.state_code (default: EK/AN/OS for portal)",
    )
    parser.add_argument("--limit", type=int, help="Cap DB rows sampled")
    parser.add_argument(
        "--supplier",
        help="Highlight rows whose supplier or title contains this substring",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON (summary + optional highlights)",
    )
    return parser


def run(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO)
    args = build_parser().parse_args(argv)
    portal: PortalKind = args.portal
    engine = create_db_engine()
    summary, comparisons, highlighted = run_crosscheck(
        engine,
        portal=portal,
        html_path=args.html_path,
        state_code=args.state_code,
        limit=args.limit,
        supplier=args.supplier,
    )
    if args.json:
        payload = {
            "summary": summary_to_dict(summary),
            "highlights": [asdict(row) for row in highlighted],
            "other_ratio": [asdict(row) for row in comparisons if row.bucket == "other_ratio"][:50],
        }
        print(json.dumps(payload, indent=2, default=str))
    else:
        _print_human(summary, comparisons, highlighted)

    code = exit_code_for_summary(summary)
    if code:
        sys.exit(code)


if __name__ == "__main__":
    run()
