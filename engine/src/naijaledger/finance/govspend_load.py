"""Load BudgIT GovSpend federal payment pages into `payments` (demo / interim leaf).

Lawful path: public download UI at https://www.govspend.ng/download/ plus the public
paginated JSON API. Founder accreditation 2026-12-11 (credit BudgIT; no other
restrictions). Prefer GET /api/payments/?page=N — POST /payments/download/ returns 500.

All-sources startup (separate PR) can register `naijaledger-govspend-load` without
Makefile changes here.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from minio import Minio
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from naijaledger.archive.storage import store_raw_bytes
from naijaledger.archive.types import ArchiveStoreResult
from naijaledger.documents.service import upsert_document_from_fetch
from naijaledger.extractions.models import ExtractionCreate, ProvenanceEdgeCreate
from naijaledger.extractions.service import (
    create_extraction,
    create_provenance_edge,
    find_provenance_edge,
)
from naijaledger.fetch.service import create_fetch_record
from naijaledger.finance.ocds import amount_to_kobo
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import (
    approve_source,
    create_source,
    get_source_by_url_and_format,
)

logger = logging.getLogger(__name__)

API_BASE = "https://app.govspend.ng/api"
SOURCE_URL = f"{API_BASE}/payments/"
USER_AGENT = "NaijaLedger/govspend-load (+civic archive; accreditation: BudgIT GovSpend 2026-12-11)"
DEFAULT_MAX_PAGES = 2
SLEEP_S = 1.0
ATTRIBUTION = (
    "Payment data: BudgIT GovSpend (govspend.ng), derived from Federal Open Treasury reporting."
)
METHOD_VERSION = "govspend-load-1"


@dataclass(frozen=True)
class GovSpendLoadSummary:
    pages_fetched: int
    inserted: int
    updated: int
    skipped: int


def beneficiary_party_type(_name: str) -> str:
    """Interim GovSpend beneficiaries are always `company` (founder / spec 0040)."""
    return "company"


def _upsert_party(connection: Connection, *, party_type: str, name: str) -> UUID:
    existing = connection.execute(
        text(
            """
            SELECT id FROM parties
            WHERE party_type = :party_type
              AND lower(canonical_name) = lower(:name)
            """
        ),
        {"party_type": party_type, "name": name},
    ).first()
    if existing is not None:
        return UUID(str(existing.id))
    inserted = connection.execute(
        text(
            """
            INSERT INTO parties (party_type, canonical_name, aliases, identifiers, meta)
            VALUES (
              :party_type, :name, CAST(:aliases AS text[]), CAST(:identifiers AS jsonb),
              CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "party_type": party_type,
            "name": name,
            "aliases": "{}",
            "identifiers": "{}",
            "meta": json.dumps({"source_kind": "govspend"}),
        },
    ).scalar_one()
    return UUID(str(inserted))


def _upsert_payment(
    connection: Connection,
    *,
    agency_id: UUID,
    beneficiary_id: UUID | None,
    amount_kobo: int,
    paid_at: datetime,
    purpose: str | None,
    source_ref: str,
    meta: dict[str, Any],
) -> tuple[UUID, bool]:
    existing = connection.execute(
        text("SELECT id FROM payments WHERE source_ref = :source_ref"),
        {"source_ref": source_ref},
    ).first()
    if existing is not None:
        connection.execute(
            text(
                """
                UPDATE payments SET
                  agency_id = :agency_id,
                  beneficiary_id = :beneficiary_id,
                  amount = :amount,
                  paid_at = :paid_at,
                  purpose = :purpose,
                  meta = CAST(:meta AS jsonb),
                  updated_at = now()
                WHERE id = :id
                """
            ),
            {
                "id": existing.id,
                "agency_id": agency_id,
                "beneficiary_id": beneficiary_id,
                "amount": amount_kobo,
                "paid_at": paid_at,
                "purpose": purpose,
                "meta": json.dumps(meta),
            },
        )
        return UUID(str(existing.id)), False
    row_id = connection.execute(
        text(
            """
            INSERT INTO payments (
              agency_id, beneficiary_id, amount, currency, paid_at, purpose, source_ref, meta
            ) VALUES (
              :agency_id, :beneficiary_id, :amount, 'NGN', :paid_at, :purpose, :source_ref,
              CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "agency_id": agency_id,
            "beneficiary_id": beneficiary_id,
            "amount": amount_kobo,
            "paid_at": paid_at,
            "purpose": purpose,
            "source_ref": source_ref,
            "meta": json.dumps(meta),
        },
    ).scalar_one()
    return UUID(str(row_id)), True


def _ensure_source(connection: Connection) -> UUID:
    source = get_source_by_url_and_format(connection, SOURCE_URL, "json")
    if source is not None:
        return source.id
    created = create_source(
        connection,
        SourceCreate(
            name="BudgIT GovSpend federal payments",
            jurisdiction="federal",
            region=None,
            category="payments",
            url=SOURCE_URL,
            fetch_method="api",
            format="json",
            expected_cadence=None,
            added_by="human:founder-accreditation-2026-12-11",
            ingest_role="leaf",
        ),
    )
    approve_source(
        connection,
        created.id,
        approved_by="human:founder-accreditation-2026-12-11",
    )
    return created.id


def _load_page_rows(
    connection: Connection,
    *,
    rows: list[Any],
    page: int,
    document_id: UUID,
    extraction_id: UUID,
) -> tuple[int, int, int]:
    inserted = 0
    updated = 0
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        payment_no = str(row.get("payment_no") or "").strip()
        org = str(row.get("organization_name") or "").strip()
        beneficiary = str(row.get("beneficiary_name") or "").strip()
        if not payment_no or not org:
            skipped += 1
            continue
        amount_kobo = amount_to_kobo(row.get("amount"))
        if amount_kobo is None:
            skipped += 1
            continue
        date_raw = str(row.get("date") or "").strip()
        try:
            paid_at = datetime.fromisoformat(date_raw).replace(tzinfo=UTC)
        except ValueError:
            skipped += 1
            continue

        agency_id = _upsert_party(connection, party_type="agency", name=org)
        beneficiary_id = None
        if beneficiary:
            beneficiary_id = _upsert_party(
                connection,
                party_type=beneficiary_party_type(beneficiary),
                name=beneficiary,
            )

        source_ref = f"govspend:{payment_no}"
        meta = {
            "source_kind": "govspend",
            "payer_code": row.get("payer_code"),
            "payment_no": payment_no,
            "attribution": ATTRIBUTION,
            "page": page,
        }
        payment_id, created = _upsert_payment(
            connection,
            agency_id=agency_id,
            beneficiary_id=beneficiary_id,
            amount_kobo=amount_kobo,
            paid_at=paid_at,
            purpose=(str(row.get("description") or "").strip() or None),
            source_ref=source_ref,
            meta=meta,
        )
        if created:
            inserted += 1
        else:
            updated += 1

        if (
            find_provenance_edge(
                connection,
                extraction_id=extraction_id,
                subject_type="payment",
                subject_id=payment_id,
            )
            is None
        ):
            create_provenance_edge(
                connection,
                ProvenanceEdgeCreate(
                    document_id=document_id,
                    extraction_id=extraction_id,
                    method="json",
                    derivation="extracted",
                    confidence=1.0,
                    page=page,
                    region={"payment_no": payment_no},
                    subject_type="payment",
                    subject_id=payment_id,
                ),
            )
    return inserted, updated, skipped


def _record_failed_fetch(
    connection: Connection,
    *,
    source_id: UUID,
    url: str,
    status_code: int | None,
    body: bytes,
    stored: ArchiveStoreResult | None,
    error: str,
) -> None:
    create_fetch_record(
        connection,
        source_id=source_id,
        url=url,
        requested_at=datetime.now(tz=UTC),
        status_code=status_code,
        ok=False,
        byte_count=len(body),
        sha256=stored["content_hash"] if stored is not None else None,
        headers=None,
        error=error,
        archive_key=stored["archive_key"] if stored is not None else None,
    )


def _process_ok_page(
    connection: Connection,
    *,
    source_id: UUID,
    url: str,
    page: int,
    response: httpx.Response,
    body: bytes,
    stored: ArchiveStoreResult,
    payload: dict[str, Any],
) -> tuple[int, int, int]:
    fetch = create_fetch_record(
        connection,
        source_id=source_id,
        url=url,
        requested_at=datetime.now(tz=UTC),
        status_code=response.status_code,
        ok=True,
        byte_count=len(body),
        sha256=stored["content_hash"],
        headers={k: str(v) for k, v in response.headers.items()},
        error=None,
        archive_key=stored["archive_key"],
    )
    doc = upsert_document_from_fetch(
        connection,
        source_id=source_id,
        first_fetch_id=fetch.id,
        sha256=stored["content_hash"],
        archive_key=stored["archive_key"],
        format="json",
        title=f"GovSpend payments page {page}",
        meta={
            "export_source": "download_page_api",
            "page": page,
            "attribution": ATTRIBUTION,
        },
    )
    document_id = doc["document_id"]
    results = payload.get("results") or []
    if not isinstance(results, list):
        results = []
    extraction = create_extraction(
        connection,
        ExtractionCreate(
            document_id=document_id,
            method="json",
            method_version=METHOD_VERSION,
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={"page": page, "row_count": len(results)},
            content_type="application/json",
            content_type_conf=1.0,
            status="parsed",
        ),
    )
    return _load_page_rows(
        connection,
        rows=results,
        page=page,
        document_id=document_id,
        extraction_id=extraction.id,
    )


def run_govspend_load(
    engine: Engine,
    *,
    minio_client: Minio,
    bucket: str,
    max_pages: int = DEFAULT_MAX_PAGES,
    client: httpx.Client | None = None,
    sleep: Callable[[float], None] | None = None,
) -> GovSpendLoadSummary:
    """Load GovSpend payment pages with per-page commits.

    Archive raw response bytes before JSON parse. Commit each page before the
    next request so a later failure cannot roll back earlier fetch/payment rows.
    """
    if max_pages < 1:
        raise ValueError("max_pages must be >= 1")

    sleeper = sleep or time.sleep
    owns_client = client is None
    http = client or httpx.Client(
        timeout=60.0,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    inserted = 0
    updated = 0
    skipped = 0
    pages_fetched = 0
    try:
        with engine.begin() as connection:
            source_id = _ensure_source(connection)

        for page in range(1, max_pages + 1):
            url = f"{SOURCE_URL}?page={page}"
            response = http.get(url)
            body = response.content
            status = response.status_code

            # Fail-closed HTTP: archive what we got, record fetch, stop.
            if status < 200 or status >= 300:
                stored_err: ArchiveStoreResult | None = None
                if body:
                    stored_err = store_raw_bytes(
                        minio_client,
                        bucket,
                        body,
                        content_type="application/json",
                    )
                with engine.begin() as connection:
                    _record_failed_fetch(
                        connection,
                        source_id=source_id,
                        url=url,
                        status_code=status,
                        body=body,
                        stored=stored_err,
                        error=f"http_{status}",
                    )
                logger.warning("GovSpend stop page=%s status=%s", page, status)
                break

            # Happy path: archive bytes before parse so MinIO always has a fetch row.
            stored = store_raw_bytes(
                minio_client,
                bucket,
                body,
                content_type="application/json",
            )
            try:
                payload = response.json()
            except (json.JSONDecodeError, ValueError) as exc:
                with engine.begin() as connection:
                    _record_failed_fetch(
                        connection,
                        source_id=source_id,
                        url=url,
                        status_code=status,
                        body=body,
                        stored=stored,
                        error=f"invalid_json:{exc}",
                    )
                logger.warning("GovSpend stop page=%s invalid JSON", page)
                break

            if not isinstance(payload, dict):
                with engine.begin() as connection:
                    _record_failed_fetch(
                        connection,
                        source_id=source_id,
                        url=url,
                        status_code=status,
                        body=body,
                        stored=stored,
                        error="payload_not_object",
                    )
                logger.warning("GovSpend stop page=%s non-object payload", page)
                break

            with engine.begin() as connection:
                page_ins, page_upd, page_skip = _process_ok_page(
                    connection,
                    source_id=source_id,
                    url=url,
                    page=page,
                    response=response,
                    body=body,
                    stored=stored,
                    payload=payload,
                )
            inserted += page_ins
            updated += page_upd
            skipped += page_skip
            pages_fetched += 1
            logger.info(
                "GovSpend page=%s inserted=%s updated=%s skipped=%s",
                page,
                page_ins,
                page_upd,
                page_skip,
            )
            if page < max_pages:
                sleeper(SLEEP_S)
    finally:
        if owns_client:
            http.close()

    return GovSpendLoadSummary(
        pages_fetched=pages_fetched,
        inserted=inserted,
        updated=updated,
        skipped=skipped,
    )
