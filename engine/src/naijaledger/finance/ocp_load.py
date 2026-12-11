"""Load OCP Data Registry state bulk JSONL.gz files (spec 0041 / #203)."""

from __future__ import annotations

import gzip
import io
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from minio import Minio
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from naijaledger.config import load_settings
from naijaledger.extractions.models import ExtractionCreate
from naijaledger.extractions.service import create_extraction
from naijaledger.fetch.capture import now_utc, persist_fetch_capture
from naijaledger.finance.loader_pacing import (
    LoaderPacing,
    RateGate,
    pace_between_publications,
    pacing_from_settings,
    retry_after_seconds,
    should_retry_status,
    sleep_backoff,
)
from naijaledger.finance.ocds_load import load_normalized_release
from naijaledger.finance.ocds_models import ProvenanceContext
from naijaledger.finance.ocp_registry import (
    DOWNLOAD_TIMEOUT_S,
    MAX_COMPRESSED_BYTES,
    MAX_DECOMPRESSED_BYTES,
    PAGE_TIMEOUT_S,
    PUBLICATIONS,
    USER_AGENT,
    LicenceRecord,
    OcpPublication,
    licence_field_is_pddl,
    licence_matches_record,
    load_licence_record,
    normalize_ocp_release,
    parse_last_retrieved,
    parse_licence_field,
    prepare_release_dict,
    publication_download_url,
    publication_page_url,
    stamp_normalized_release,
)
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import list_sources

logger = logging.getLogger("naijaledger.finance.ocp_load")

HttpGet = Callable[..., httpx.Response]
ArchiveHook = Callable[[str, bytes], None]


@dataclass
class PublicationSummary:
    state: str
    publication_id: str
    retrieved_on: str
    releases: int = 0
    awards_written: int = 0
    awards_positive_amount: int = 0
    awards_skipped: int = 0
    skip_reason: str = ""
    auth_stop: bool = False


@dataclass
class LoadHooks:
    """Test seams: override HTTP and observe archive-before-parse order."""

    http_get: HttpGet | None = None
    on_archived: ArchiveHook | None = None
    sleep: Callable[[float], None] = time.sleep
    events: list[str] = field(default_factory=list)
    pacing: LoaderPacing | None = None


def find_source_for_publication(
    connection: Connection,
    publication: OcpPublication,
) -> SourceRecord | None:
    download = publication_download_url(publication.publication_id).rstrip("/")
    page = publication_page_url(publication.publication_id).rstrip("/")
    matches = [
        source for source in list_sources(connection) if source.url.rstrip("/") in {download, page}
    ]
    if not matches:
        return None
    # Prefer approved download-URL rows when both page and download seeds exist.
    approved = [source for source in matches if source.status == "approved"]
    if approved:
        download_hits = [source for source in approved if source.url.rstrip("/") == download]
        return download_hits[0] if download_hits else approved[0]
    return matches[0]


def _get(
    hooks: LoadHooks,
    client: httpx.Client | None,
    url: str,
    *,
    timeout: float,
) -> httpx.Response:
    if hooks.http_get is not None:
        return hooks.http_get(url, timeout=timeout)
    assert client is not None
    return client.get(url, timeout=timeout, follow_redirects=True)


def _hooks_pacing(hooks: LoadHooks) -> LoaderPacing:
    if hooks.pacing is not None:
        return hooks.pacing
    try:
        return pacing_from_settings(load_settings())
    except Exception:
        return LoaderPacing()


def _request_with_retry(
    hooks: LoadHooks,
    client: httpx.Client | None,
    url: str,
    *,
    timeout: float,
) -> httpx.Response | str:
    """Return response, or a skip/stop reason string."""
    pacing = _hooks_pacing(hooks)
    for attempt in range(pacing.max_retries):
        try:
            response = _get(hooks, client, url, timeout=timeout)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt + 1 >= pacing.max_retries:
                logger.warning("OCP request transport failure url=%s err=%s", url, exc)
                return "fetch_failed"
            sleep_backoff(pacing, attempt, reason="transport", sleep=hooks.sleep)
            continue
        if response.status_code in {401, 403}:
            return "stop_auth"
        if should_retry_status(response.status_code):
            if attempt + 1 >= pacing.max_retries:
                logger.warning(
                    "OCP request retry exhausted url=%s status=%s", url, response.status_code
                )
                return "fetch_failed"
            retry_after = retry_after_seconds(response.headers, fallback=0.0)
            sleep_backoff(
                pacing,
                attempt,
                reason=f"http_{response.status_code}",
                sleep=hooks.sleep,
                retry_after_s=retry_after,
            )
            continue
        if response.status_code >= 400:
            logger.warning("OCP request HTTP error url=%s status=%s", url, response.status_code)
            return "fetch_failed"
        return response
    return "fetch_failed"


def _download_body_capped(
    hooks: LoadHooks,
    client: httpx.Client | None,
    url: str,
    *,
    timeout: float,
) -> tuple[httpx.Response, bytes] | str:
    """Fetch download bytes with a compressed-size cap (stream when no test hook)."""
    if hooks.http_get is not None:
        result = _request_with_retry(hooks, client, url, timeout=timeout)
        if isinstance(result, str):
            return result
        body = result.content
        if len(body) > MAX_COMPRESSED_BYTES:
            logger.warning("OCP download exceeded compressed cap url=%s bytes=%s", url, len(body))
            return "fetch_failed"
        return result, body

    assert client is not None
    pacing = _hooks_pacing(hooks)
    last_error: Exception | None = None
    for attempt in range(pacing.max_retries):
        try:
            with client.stream("GET", url, timeout=timeout, follow_redirects=True) as response:
                if response.status_code in {401, 403}:
                    return "stop_auth"
                if should_retry_status(response.status_code):
                    if attempt + 1 >= pacing.max_retries:
                        logger.warning(
                            "OCP download retry exhausted url=%s status=%s",
                            url,
                            response.status_code,
                        )
                        return "fetch_failed"
                    retry_after = retry_after_seconds(response.headers, fallback=0.0)
                    sleep_backoff(
                        pacing,
                        attempt,
                        reason=f"http_{response.status_code}",
                        sleep=hooks.sleep,
                        retry_after_s=retry_after,
                    )
                    continue
                if response.status_code >= 400:
                    logger.warning(
                        "OCP download HTTP error url=%s status=%s", url, response.status_code
                    )
                    return "fetch_failed"
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_COMPRESSED_BYTES:
                        logger.warning(
                            "OCP download exceeded compressed cap url=%s bytes=%s", url, total
                        )
                        return "fetch_failed"
                    chunks.append(chunk)
                body = b"".join(chunks)
                frozen = httpx.Response(
                    response.status_code,
                    headers=response.headers,
                    content=body,
                    request=response.request,
                )
                return frozen, body
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = exc
            if attempt + 1 >= pacing.max_retries:
                logger.warning("OCP download transport failure url=%s err=%s", url, exc)
                return "fetch_failed"
            sleep_backoff(pacing, attempt, reason="transport", sleep=hooks.sleep)
            continue
    logger.warning("OCP download failed url=%s err=%s", url, last_error)
    return "fetch_failed"


def _iter_jsonl_gz(body: bytes) -> Iterator[dict[str, Any]]:
    if len(body) > MAX_COMPRESSED_BYTES:
        raise ValueError("compressed_too_large")
    decompressed = 0
    with gzip.GzipFile(fileobj=io.BytesIO(body)) as gz:
        while True:
            remaining = MAX_DECOMPRESSED_BYTES - decompressed
            if remaining <= 0:
                raise ValueError("decompressed_too_large")
            line = gz.readline(remaining + 1)
            if not line:
                break
            if len(line) > remaining:
                raise ValueError("line_too_large")
            decompressed += len(line)
            line_text = line.decode("utf-8").strip()
            if not line_text:
                continue
            yield json.loads(line_text)


def _gate_publication(
    publication: OcpPublication,
    *,
    licences_dir: Path,
    hooks: LoadHooks,
    client: httpx.Client | None,
) -> tuple[LicenceRecord | None, date | None, str]:
    record = load_licence_record(licences_dir, publication.slug)
    if record is None:
        return None, None, "no_licence_record"
    if not licence_field_is_pddl(record.phrase) and not record.ingest_override:
        logger.warning(
            "OCP signed licence record is not PDDL slug=%s phrase=%s",
            publication.slug,
            record.phrase,
        )
        return None, None, "licence_not_pddl"
    if record.ingest_override:
        logger.info(
            "OCP founder ingest_override slug=%s signed_by=%s",
            publication.slug,
            record.signed_by,
        )
    expected_page = publication_page_url(publication.publication_id).rstrip("/")
    if record.publication_url.rstrip("/") != expected_page:
        logger.warning(
            "OCP licence record URL mismatch slug=%s record=%s expected=%s",
            publication.slug,
            record.publication_url,
            expected_page,
        )
        return None, None, "no_licence_record"

    page_result = _request_with_retry(
        hooks,
        client,
        publication_page_url(publication.publication_id),
        timeout=PAGE_TIMEOUT_S,
    )
    if page_result == "stop_auth":
        return None, None, "stop_auth"
    if isinstance(page_result, str):
        return None, None, page_result

    field = parse_licence_field(page_result.text)
    if field is None or not field.strip():
        return None, None, "no_open_licence"
    if not licence_matches_record(field, record):
        return None, None, "licence_mismatch"

    retrieved = parse_last_retrieved(page_result.text)
    if retrieved is None:
        logger.warning(
            "OCP page missing Last retrieved publication_id=%s", publication.publication_id
        )
        return None, None, "fetch_failed"
    return record, retrieved, ""


def load_publication_body(
    connection: Connection,
    source: SourceRecord,
    publication: OcpPublication,
    body: bytes,
    *,
    retrieved_on: date,
    minio_client: Minio,
    bucket: str,
    hooks: LoadHooks | None = None,
    max_releases: int | None = None,
    status_code: int = 200,
    headers: dict[str, Any] | None = None,
    licence_record: LicenceRecord | None = None,
) -> PublicationSummary:
    hooks = hooks or LoadHooks()
    summary = PublicationSummary(
        state=publication.state_name,
        publication_id=publication.publication_id,
        retrieved_on=retrieved_on.isoformat(),
    )
    download_url = publication_download_url(publication.publication_id)
    hooks.events.append("archive_start")
    if hooks.on_archived is not None:
        hooks.on_archived(download_url, body)
    capture = persist_fetch_capture(
        connection,
        source,
        url=download_url,
        requested_at=now_utc(),
        status_code=status_code,
        body=body,
        headers=headers or {"content-type": "application/gzip"},
        error=None,
        minio_client=minio_client,
        bucket=bucket,
        document_title=f"OCP {publication.state_name} full.jsonl.gz",
        document_meta={
            "ocp_publication_id": publication.publication_id,
            "ocp_retrieved_on": retrieved_on.isoformat(),
            **(
                {
                    "licence_ingest_override": True,
                    "licence_phrase": licence_record.phrase,
                    "licence_signed_by": licence_record.signed_by,
                }
                if licence_record is not None and licence_record.ingest_override
                else {}
            ),
        },
    )
    hooks.events.append("archive_done")
    if not capture["ok"] or capture["document_id"] is None:
        summary.skip_reason = "fetch_failed"
        return summary

    document_id = capture["document_id"]
    hooks.events.append("parse_start")

    failed_releases = 0
    extraction_id = None
    try:
        with connection.begin_nested():
            extraction_payload: dict[str, Any] = {
                "release_count": 0,
                "publication_id": publication.publication_id,
            }
            if licence_record is not None and licence_record.ingest_override:
                extraction_payload["licence_ingest_override"] = True
                extraction_payload["licence_phrase"] = licence_record.phrase
                extraction_payload["licence_signed_by"] = licence_record.signed_by
            extraction = create_extraction(
                connection,
                ExtractionCreate(
                    document_id=document_id,
                    method="json",
                    method_version="ocp-registry-bulk-1",
                    derivation="extracted",
                    confidence=1.0,
                    ok=True,
                    payload=extraction_payload,
                    content_type="application/gzip",
                    content_type_conf=1.0,
                    status="parsed",
                ),
            )
            extraction_id = extraction.id
            for raw in _iter_jsonl_gz(body):
                if max_releases is not None and summary.releases >= max_releases:
                    break
                try:
                    with connection.begin_nested():
                        prepared = prepare_release_dict(raw)
                        normalized = normalize_ocp_release(prepared)
                        stamp_normalized_release(
                            normalized,
                            state_code=publication.state_code,
                            publication_id=publication.publication_id,
                            retrieved_on=retrieved_on,
                        )
                        region: dict[str, Any] = {
                            "ocid": normalized.ocid,
                            "publication_id": publication.publication_id,
                        }
                        if licence_record is not None and licence_record.ingest_override:
                            region["licence_ingest_override"] = True
                            region["licence_phrase"] = licence_record.phrase
                        provenance = ProvenanceContext(
                            document_id=document_id,
                            extraction_id=extraction.id,
                            method="json",
                            derivation="extracted",
                            confidence=1.0,
                            region=region,
                        )
                        result = load_normalized_release(
                            connection, normalized, provenance=provenance, identity="ocp"
                        )
                except Exception:
                    logger.exception(
                        "OCP release load failed publication_id=%s ocid=%s",
                        publication.publication_id,
                        raw.get("ocid") if isinstance(raw, dict) else None,
                    )
                    failed_releases += 1
                    continue
                summary.releases += 1
                summary.awards_written += len(result.award_ids)
                summary.awards_skipped += result.awards_skipped
                if normalized.skipped:
                    logger.warning(
                        "OCP normalizer dropped rows publication_id=%s ocid=%s skipped=%s",
                        publication.publication_id,
                        normalized.ocid,
                        normalized.skipped,
                    )
                for award in normalized.awards[: len(result.award_ids)]:
                    if award.value_amount is not None and award.value_amount > 0:
                        summary.awards_positive_amount += 1
    except (ValueError, gzip.BadGzipFile, OSError, EOFError) as exc:
        logger.warning(
            "OCP body parse failed publication_id=%s err=%s releases_before_rollback=%s",
            publication.publication_id,
            exc,
            summary.releases,
        )
        summary.releases = 0
        summary.awards_written = 0
        summary.awards_positive_amount = 0
        summary.awards_skipped = 0
        create_extraction(
            connection,
            ExtractionCreate(
                document_id=document_id,
                method="json",
                method_version="ocp-registry-bulk-1",
                derivation="extracted",
                confidence=1.0,
                ok=False,
                payload={"error": str(exc), "publication_id": publication.publication_id},
                content_type="application/gzip",
                content_type_conf=1.0,
                status="failed",
            ),
        )
        summary.skip_reason = "fetch_failed"
        return summary

    connection.execute(
        text(
            """
            UPDATE extractions
            SET payload = jsonb_set(
                jsonb_set(
                    COALESCE(payload, '{}'::jsonb),
                    '{release_count}',
                    to_jsonb(CAST(:release_count AS int))
                ),
                '{failed_releases}',
                to_jsonb(CAST(:failed_releases AS int))
            )
            WHERE id = :id
            """
        ),
        {
            "id": extraction_id,
            "release_count": summary.releases,
            "failed_releases": failed_releases,
        },
    )

    # Only mark complete when the full gzip was consumed without caps or failures.
    if max_releases is None and failed_releases == 0 and summary.skip_reason is None:
        connection.execute(
            text(
                """
                UPDATE documents
                SET meta = COALESCE(meta, '{}'::jsonb) || jsonb_build_object(
                    'ocp_load_complete', true
                )
                WHERE id = :document_id
                """
            ),
            {"document_id": document_id},
        )

    return summary


def publication_already_loaded(connection: Connection, publication_id: str) -> bool:
    """True when a prior *complete* OCP load exists for this publication."""
    row = connection.execute(
        text(
            """
            SELECT 1
            FROM documents
            WHERE meta->>'ocp_publication_id' = :publication_id
              AND meta->>'ocp_load_complete' = 'true'
            LIMIT 1
            """
        ),
        {"publication_id": publication_id},
    ).first()
    return row is not None


def load_one_publication(
    connection: Connection,
    publication: OcpPublication,
    *,
    minio_client: Minio,
    bucket: str,
    licences_dir: Path,
    hooks: LoadHooks,
    client: httpx.Client | None,
    max_releases: int | None = None,
    refresh: bool = False,
) -> PublicationSummary:
    summary = PublicationSummary(
        state=publication.state_name,
        publication_id=publication.publication_id,
        retrieved_on="",
    )
    if not refresh and publication_already_loaded(connection, publication.publication_id):
        summary.skip_reason = "already_loaded"
        logger.info(
            "OCP skip already_loaded publication_id=%s state=%s",
            publication.publication_id,
            publication.state_name,
        )
        return summary
    licence_record, retrieved, reason = _gate_publication(
        publication,
        licences_dir=licences_dir,
        hooks=hooks,
        client=client,
    )
    if reason == "stop_auth":
        summary.skip_reason = "fetch_failed"
        summary.auth_stop = True
        logger.error(
            "OCP registry returned 401/403; stopping job publication_id=%s",
            publication.publication_id,
        )
        return summary
    if reason:
        summary.skip_reason = reason
        if reason == "fetch_failed":
            logger.warning(
                "OCP gate fetch_failed publication_id=%s state=%s",
                publication.publication_id,
                publication.state_name,
            )
        return summary
    assert retrieved is not None

    source = find_source_for_publication(connection, publication)
    if source is None or source.status != "approved":
        summary.skip_reason = "fetch_failed"
        logger.warning(
            "OCP publication has no approved source row publication_id=%s status=%s",
            publication.publication_id,
            getattr(source, "status", None),
        )
        return summary

    download_result = _download_body_capped(
        hooks,
        client,
        publication_download_url(publication.publication_id),
        timeout=DOWNLOAD_TIMEOUT_S,
    )
    if download_result == "stop_auth":
        summary.skip_reason = "fetch_failed"
        summary.auth_stop = True
        logger.error(
            "OCP registry returned 401/403 on download; stopping job publication_id=%s",
            publication.publication_id,
        )
        return summary
    if isinstance(download_result, str):
        summary.skip_reason = download_result
        return summary
    response, body = download_result

    return load_publication_body(
        connection,
        source,
        publication,
        body,
        retrieved_on=retrieved,
        minio_client=minio_client,
        bucket=bucket,
        hooks=hooks,
        max_releases=max_releases,
        status_code=response.status_code,
        headers=dict(response.headers),
        licence_record=licence_record,
    )


def _run_publications(
    *,
    open_connection: Callable[[], Any],
    minio_client: Minio,
    bucket: str,
    licences_dir: Path,
    hooks: LoadHooks,
    max_releases: int | None,
    publications: tuple[OcpPublication, ...],
    refresh: bool = False,
) -> list[PublicationSummary]:
    summaries: list[PublicationSummary] = []
    client: httpx.Client | None = None
    if hooks.http_get is None:
        client = httpx.Client(headers={"User-Agent": USER_AGENT})
    pacing = _hooks_pacing(hooks)
    use_parallel = pacing.concurrency > 1 and hooks.http_get is None

    def _load_pub(publication: OcpPublication) -> PublicationSummary:
        with open_connection() as connection:
            return load_one_publication(
                connection,
                publication,
                minio_client=minio_client,
                bucket=bucket,
                licences_dir=licences_dir,
                hooks=hooks,
                client=client,
                max_releases=max_releases,
                refresh=refresh,
            )

    try:
        if not use_parallel:
            for index, publication in enumerate(publications):
                if index > 0:
                    pace_between_publications(pacing, sleep=hooks.sleep)
                loaded = _load_pub(publication)
                summaries.append(loaded)
                if loaded.auth_stop:
                    break
            return summaries

        gate = RateGate(
            pacing.publication_delay_s,
            sleep=hooks.sleep,
            jitter_ratio=pacing.jitter_ratio,
        )
        stop_auth = threading.Event()
        logger.info(
            "OCP parallel publications concurrency=%s publication_delay=%.2fs refresh=%s",
            pacing.concurrency,
            pacing.publication_delay_s,
            refresh,
        )

        def _one(publication: OcpPublication) -> PublicationSummary:
            gate.wait()
            if stop_auth.is_set():
                return PublicationSummary(
                    state=publication.state_name,
                    publication_id=publication.publication_id,
                    retrieved_on="",
                    skip_reason="stopped_auth",
                )
            loaded = _load_pub(publication)
            if loaded.auth_stop:
                stop_auth.set()
            return loaded

        with ThreadPoolExecutor(max_workers=pacing.concurrency) as pool:
            future_map = {pool.submit(_one, pub): pub for pub in publications}
            by_id: dict[str, PublicationSummary] = {}
            for future in as_completed(future_map):
                if future.cancelled():
                    continue
                pub = future_map[future]
                loaded = future.result()
                by_id[pub.publication_id] = loaded
                if loaded.auth_stop or stop_auth.is_set():
                    for pending in future_map:
                        pending.cancel()
            # Preserve registry order in the summary table; stop after auth_stop.
            for publication in publications:
                ordered = by_id.get(publication.publication_id)
                if ordered is None:
                    break
                summaries.append(ordered)
                if ordered.auth_stop:
                    break
    finally:
        if client is not None:
            client.close()

    return summaries


class _SharedConnection:
    """Context manager that yields an existing connection without closing it."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def __enter__(self) -> Connection:
        return self._connection

    def __exit__(self, *args: object) -> None:
        return None


def load_all_publications(
    connection: Connection,
    *,
    minio_client: Minio,
    bucket: str,
    licences_dir: Path,
    hooks: LoadHooks | None = None,
    max_releases: int | None = None,
    publications: tuple[OcpPublication, ...] | None = None,
    refresh: bool = False,
) -> list[PublicationSummary]:
    """Load publications sharing one connection (unit tests)."""
    hooks = hooks or LoadHooks()
    # Shared connection is not thread-safe — force serial regardless of defaults.
    if hooks.pacing is None:
        hooks.pacing = LoaderPacing(concurrency=1)
    else:
        hooks.pacing = replace(hooks.pacing, concurrency=1)
    return _run_publications(
        open_connection=lambda: _SharedConnection(connection),
        minio_client=minio_client,
        bucket=bucket,
        licences_dir=licences_dir,
        hooks=hooks,
        max_releases=max_releases,
        publications=publications or PUBLICATIONS,
        refresh=refresh,
    )


def run_load_job(
    engine: Engine,
    *,
    minio_client: Minio,
    bucket: str,
    licences_dir: Path,
    hooks: LoadHooks | None = None,
    max_releases: int | None = None,
    publications: tuple[OcpPublication, ...] | None = None,
    refresh: bool = False,
) -> list[PublicationSummary]:
    """One transaction per publication so a late failure does not roll back earlier states.

    Default skips publications already archived (``already_loaded``). Pass
    ``refresh=True`` to re-download and upsert again.
    """
    hooks = hooks or LoadHooks()
    if hooks.pacing is None:
        hooks.pacing = pacing_from_settings(load_settings())
    return _run_publications(
        open_connection=engine.begin,
        minio_client=minio_client,
        bucket=bucket,
        licences_dir=licences_dir,
        hooks=hooks,
        max_releases=max_releases,
        publications=publications or PUBLICATIONS,
        refresh=refresh,
    )


def format_summary_line(summary: PublicationSummary) -> str:
    return (
        f"{summary.state}\t{summary.publication_id}\t{summary.retrieved_on}\t"
        f"{summary.releases}\t{summary.awards_written}\t"
        f"{summary.awards_positive_amount}\t{summary.skip_reason}"
    )
