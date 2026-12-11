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
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin
from uuid import UUID

import httpx
from minio import Minio
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError

from naijaledger.archive.storage import store_raw_bytes
from naijaledger.archive.types import ArchiveStoreResult
from naijaledger.config import load_settings
from naijaledger.documents.service import upsert_document_from_fetch
from naijaledger.extractions.models import ExtractionCreate, ProvenanceEdgeCreate
from naijaledger.extractions.service import (
    create_extraction,
    create_provenance_edge,
    find_provenance_edge,
)
from naijaledger.fetch.service import create_fetch_record
from naijaledger.finance.loader_pacing import (
    LoaderPacing,
    RateGate,
    pacing_from_settings,
    retry_after_seconds,
    should_retry_status,
    sleep_backoff,
)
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
    resumed_from_page: int = 1
    last_page: int | None = None
    mode: str = "resume"
    failed_pages: int = 0


def beneficiary_party_type(_name: str) -> str:
    """Interim GovSpend beneficiaries are always `company` (founder / spec 0040)."""
    return "company"


def _select_party_id(connection: Connection, *, party_type: str, name: str) -> UUID | None:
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
    if existing is None:
        return None
    return UUID(str(existing.id))


def _upsert_party(connection: Connection, *, party_type: str, name: str) -> UUID:
    existing_id = _select_party_id(connection, party_type=party_type, name=name)
    if existing_id is not None:
        return existing_id
    try:
        with connection.begin_nested():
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
    except IntegrityError:
        raced = _select_party_id(connection, party_type=party_type, name=name)
        if raced is None:
            raise
        return raced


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
    update_params = {
        "agency_id": agency_id,
        "beneficiary_id": beneficiary_id,
        "amount": amount_kobo,
        "paid_at": paid_at,
        "purpose": purpose,
        "meta": json.dumps(meta),
    }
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
            {"id": existing.id, **update_params},
        )
        return UUID(str(existing.id)), False
    try:
        with connection.begin_nested():
            row_id = connection.execute(
                text(
                    """
                    INSERT INTO payments (
                      agency_id, beneficiary_id, amount, currency,
                      paid_at, purpose, source_ref, meta
                    ) VALUES (
                      :agency_id, :beneficiary_id, :amount, 'NGN', :paid_at, :purpose, :source_ref,
                      CAST(:meta AS jsonb)
                    )
                    RETURNING id
                    """
                ),
                {"source_ref": source_ref, **update_params},
            ).scalar_one()
            return UUID(str(row_id)), True
    except IntegrityError:
        raced = connection.execute(
            text("SELECT id FROM payments WHERE source_ref = :source_ref"),
            {"source_ref": source_ref},
        ).first()
        if raced is None:
            raise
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
            {"id": raced.id, **update_params},
        )
        return UUID(str(raced.id)), False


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


def _collapse_url_path(path: str) -> str | None:
    """Resolve ``.`` / ``..`` path segments; return None if ``..`` escapes the root."""
    parts: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
            continue
        parts.append(part)
    return "/" + "/".join(parts)


def normalize_govspend_next_url(raw_next: object, *, current_url: str) -> str | None:
    """Accept only https://app.govspend.ng/api/payments… next links (SSRF-safe).

    Uses ``httpx.URL`` (the parser that sends the request) plus path-segment
    collapse so ``..`` / ``%2e%2e`` cannot leave ``/api/payments``.
    """
    if raw_next is None or raw_next is False:
        return None
    text = str(raw_next).strip()
    if not text:
        return None
    try:
        candidate = httpx.URL(urljoin(current_url, text))
    except httpx.InvalidURL:
        return None
    if candidate.scheme != "https":
        return None
    if candidate.username or candidate.password:
        return None
    host = (candidate.host or "").lower().rstrip(".")
    if host != "app.govspend.ng":
        return None
    if candidate.port not in (None, 443):
        return None
    raw_path = candidate.path or ""
    if "%" in raw_path or "\\" in raw_path:
        # Reject residual encodings / backslashes after httpx parse (e.g. %252e).
        return None
    normalized_path = _collapse_url_path(raw_path)
    if normalized_path is None or "%" in normalized_path or "\\" in normalized_path:
        return None
    if normalized_path != "/api/payments" and not normalized_path.startswith("/api/payments/"):
        return None
    # Ensure trailing slash matches the API leaf when path is exactly payments.
    if normalized_path == "/api/payments":
        normalized_path = "/api/payments/"
    return str(candidate.copy_with(path=normalized_path, username=None, password=None))


def _fetch_govspend_page(
    http: httpx.Client,
    url: str,
    *,
    pacing: LoaderPacing,
    sleep: Callable[[float], None],
) -> httpx.Response:
    """GET one GovSpend page with paced retries on 429/5xx/transport errors."""
    last_error: Exception | None = None
    for attempt in range(pacing.max_retries):
        try:
            response = http.get(url)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = exc
            if attempt + 1 >= pacing.max_retries:
                raise
            sleep_backoff(pacing, attempt, reason="transport", sleep=sleep)
            continue
        if response.status_code in {401, 403}:
            return response
        if should_retry_status(response.status_code):
            if attempt + 1 >= pacing.max_retries:
                return response
            retry_after = retry_after_seconds(response.headers, fallback=0.0)
            sleep_backoff(
                pacing,
                attempt,
                reason=f"http_{response.status_code}",
                sleep=sleep,
                retry_after_s=retry_after,
            )
            continue
        return response
    if last_error is not None:
        raise last_error
    raise RuntimeError(f"GovSpend fetch exhausted retries for {url}")


def max_loaded_govspend_page(connection: Connection) -> int:
    """Contiguous archived prefix length (highest N with pages 1..N present).

    Concurrent workers may commit out of order; using MAX(page) alone would skip
    holes forever. Resume starts at contiguous_prefix + 1.
    """
    rows = connection.execute(
        text(
            """
            SELECT DISTINCT (meta->>'page')::int AS page
            FROM documents
            WHERE meta->>'export_source' = 'download_page_api'
              AND meta ? 'page'
              AND (meta->>'page') ~ '^[0-9]+$'
            ORDER BY 1
            """
        )
    ).all()
    pages = {int(row.page) for row in rows if row.page is not None and int(row.page) >= 1}
    contiguous = 0
    while (contiguous + 1) in pages:
        contiguous += 1
    return contiguous


def _persist_govspend_page(
    engine: Engine,
    *,
    source_id: UUID,
    minio_client: Minio,
    bucket: str,
    page: int,
    url: str,
    response: httpx.Response,
) -> tuple[int, int, int] | None:
    """Archive + commit one page. Returns row counts, or None when fail-closed."""
    body = response.content
    status = response.status_code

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
        return None

    # Archive before parse so MinIO always has bytes for a failed JSON page.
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
        return None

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
        return None

    with engine.begin() as connection:
        return _process_ok_page(
            connection,
            source_id=source_id,
            url=url,
            page=page,
            response=response,
            body=body,
            stored=stored,
            payload=payload,
        )


def run_govspend_load(
    engine: Engine,
    *,
    minio_client: Minio,
    bucket: str,
    max_pages: int | None = None,
    client: httpx.Client | None = None,
    pacing: LoaderPacing | None = None,
    sleep: Callable[[float], None] | None = None,
    resume: bool = True,
    refresh: bool = False,
) -> GovSpendLoadSummary:
    """Load GovSpend payments (uncapped by default).

    Durability / resume
    -------------------
    - Payments upsert on ``source_ref=govspend:{payment_no}`` (deduped).
    - Page archives store ``meta.page``; default ``resume=True`` continues after
      the contiguous archived prefix (pages 1..N) so holes are filled.
    - ``refresh=True`` re-walks from page 1 (still upserts; no duplicates).
    - Durable unless the demo DB / archive is wiped.

    Speed
    -----
    Parallel page workers (``LOADER_CONCURRENCY``) + global ``RateGate`` on
    request starts. Pacing ≠ row caps. Per-page commits keep earlier pages durable.
    """
    if max_pages is not None and max_pages < 1:
        raise ValueError("max_pages must be >= 1 when set")
    if refresh:
        resume = False

    settings = load_settings()
    pace = pacing or pacing_from_settings(settings)
    sleeper = sleep or time.sleep
    gate = RateGate(
        pace.request_delay_s,
        sleep=sleeper,
        jitter_ratio=pace.jitter_ratio,
    )
    mode = "refresh" if refresh else ("resume" if resume else "full")

    owns_client = client is None
    http = client or httpx.Client(
        timeout=60.0,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        limits=httpx.Limits(max_connections=max(pace.concurrency + 2, 4)),
    )
    inserted = 0
    updated = 0
    skipped = 0
    pages_fetched = 0
    failed_pages = 0
    start_page = 1
    last_page: int | None = None
    try:
        with engine.begin() as connection:
            source_id = _ensure_source(connection)
            already = max_loaded_govspend_page(connection) if resume else 0

        gate.wait()
        probe_url = f"{SOURCE_URL}?page=1"
        probe = _fetch_govspend_page(http, probe_url, pacing=pace, sleep=sleeper)
        probe_ok = 200 <= probe.status_code < 300
        try:
            probe_payload = probe.json() if probe_ok else None
        except (json.JSONDecodeError, ValueError):
            probe_payload = None
        if not probe_ok or not isinstance(probe_payload, dict):
            # Fail-closed on page 1; no parallel walk without a usable probe.
            _persist_govspend_page(
                engine,
                source_id=source_id,
                minio_client=minio_client,
                bucket=bucket,
                page=1,
                url=probe_url,
                response=probe,
            )
            return GovSpendLoadSummary(
                pages_fetched=0,
                inserted=0,
                updated=0,
                skipped=0,
                resumed_from_page=1 if not resume else already + 1,
                last_page=None,
                mode=mode,
                failed_pages=1,
            )

        api_last_raw = probe_payload.get("last")
        api_last: int | None = int(api_last_raw) if api_last_raw is not None else None
        last_page = api_last
        rejected_next: object | None = None
        if last_page is None:
            # Prefer smoke ``max_pages`` over a serial next-walk that double-fetches.
            if max_pages is not None:
                last_page = max_pages
            else:
                # Fallback: walk ``next`` links only (serial), with SSRF guard.
                last_page = 1
                current_url = probe_url
                raw_next = probe_payload.get("next")
                while raw_next:
                    candidate = normalize_govspend_next_url(raw_next, current_url=current_url)
                    if candidate is None:
                        rejected_next = raw_next
                        logger.warning(
                            "GovSpend stop last-page probe rejected next=%r page=%s",
                            raw_next,
                            last_page,
                        )
                        break
                    last_page += 1
                    gate.wait()
                    nxt_resp = _fetch_govspend_page(http, candidate, pacing=pace, sleep=sleeper)
                    if not (200 <= nxt_resp.status_code < 300):
                        logger.warning(
                            "GovSpend stop last-page probe status=%s url=%s",
                            nxt_resp.status_code,
                            candidate,
                        )
                        break
                    current_url = candidate
                    try:
                        nxt_payload = nxt_resp.json()
                    except (json.JSONDecodeError, ValueError):
                        break
                    if not isinstance(nxt_payload, dict):
                        break
                    raw_next = nxt_payload.get("next")

        # Smoke caps walk explicit ?page=1..N when API omits ``last``.
        if max_pages is None:
            end_page = last_page
        elif api_last is not None:
            end_page = min(api_last, max_pages)
        else:
            end_page = max_pages

        start_page = (already + 1) if resume else 1
        if start_page > end_page:
            logger.info(
                "GovSpend resume: already complete through page=%s (last=%s)",
                already,
                last_page,
            )
            return GovSpendLoadSummary(
                pages_fetched=0,
                inserted=0,
                updated=0,
                skipped=0,
                resumed_from_page=start_page,
                last_page=last_page,
                mode=mode,
            )

        pages = list(range(start_page, end_page + 1))
        logger.info(
            "GovSpend load mode=%s pages=%s..%s concurrency=%s delay=%.2fs",
            mode,
            start_page,
            end_page,
            pace.concurrency,
            pace.request_delay_s,
        )

        def _one(page: int) -> tuple[int, int, int, int] | None:
            url = f"{SOURCE_URL}?page={page}"
            gate.wait()
            response = _fetch_govspend_page(http, url, pacing=pace, sleep=sleeper)
            counts = _persist_govspend_page(
                engine,
                source_id=source_id,
                minio_client=minio_client,
                bucket=bucket,
                page=page,
                url=url,
                response=response,
            )
            if counts is None:
                return None
            page_ins, page_upd, page_skip = counts
            logger.info(
                "GovSpend page=%s inserted=%s updated=%s skipped=%s",
                page,
                page_ins,
                page_upd,
                page_skip,
            )
            return page, page_ins, page_upd, page_skip

        # If resume skipped page 1, we still probed it for ``last`` only — do not
        # double-write page 1 unless start_page == 1.
        if start_page == 1:
            counts = _persist_govspend_page(
                engine,
                source_id=source_id,
                minio_client=minio_client,
                bucket=bucket,
                page=1,
                url=probe_url,
                response=probe,
            )
            if counts is not None:
                page_ins, page_upd, page_skip = counts
                inserted += page_ins
                updated += page_upd
                skipped += page_skip
                pages_fetched += 1
            else:
                failed_pages += 1
            pages = [page for page in pages if page != 1]
            if rejected_next is not None:
                stored_next = store_raw_bytes(
                    minio_client,
                    bucket,
                    probe.content,
                    content_type="application/json",
                )
                with engine.begin() as connection:
                    _record_failed_fetch(
                        connection,
                        source_id=source_id,
                        url=probe_url,
                        status_code=probe.status_code,
                        body=probe.content,
                        stored=stored_next,
                        error=f"invalid_next:{rejected_next!r}",
                    )

        workers = max(1, pace.concurrency)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_one, page) for page in pages]
            for future in as_completed(futures):
                result = future.result()
                if result is None:
                    failed_pages += 1
                    continue
                _page, page_ins, page_upd, page_skip = result
                inserted += page_ins
                updated += page_upd
                skipped += page_skip
                pages_fetched += 1
    finally:
        if owns_client:
            http.close()

    return GovSpendLoadSummary(
        pages_fetched=pages_fetched,
        inserted=inserted,
        updated=updated,
        skipped=skipped,
        resumed_from_page=start_page,
        last_page=last_page,
        mode=mode,
        failed_pages=failed_pages,
    )
