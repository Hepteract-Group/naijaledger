"""Run normalize_load: adapter → extraction → canonical finance upserts."""

from __future__ import annotations

import logging
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import UUID

from docling.document_converter import DocumentConverter
from minio import Minio
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.archive.storage import fetch_raw_bytes
from naijaledger.config import Settings, load_settings
from naijaledger.documents.models import Document
from naijaledger.documents.service import get_document
from naijaledger.extractions.models import ExtractionCreate
from naijaledger.extractions.service import create_extraction
from naijaledger.finance.adapters import LoadIdentity, adapter_for_source
from naijaledger.finance.budget_document import DocumentRole, classify_appropriation_document
from naijaledger.finance.budget_load import load_budget_lines
from naijaledger.finance.budget_map import infer_fiscal_year, map_docling_dict_to_budget_result
from naijaledger.finance.ocds import normalize_ocds_document
from naijaledger.finance.ocds_load import load_normalized_release
from naijaledger.finance.ocds_models import NormalizedRelease, ProvenanceContext
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import get_source

logger = logging.getLogger("naijaledger.finance.normalize_load")


def _fiscal_year_candidates(
    connection: Connection,
    document: Document,
    source: SourceRecord,
) -> list[str | None]:
    """Prefer child fetch URL + discovery catalog_url — titles are often ``download``."""
    candidates: list[str | None] = []
    meta = document.meta if isinstance(document.meta, dict) else {}
    discovery = meta.get("discovery") if isinstance(meta.get("discovery"), dict) else {}
    if document.first_fetch_id is not None:
        fetch_url = connection.execute(
            text("SELECT url FROM fetch_records WHERE id = :id"),
            {"id": document.first_fetch_id},
        ).scalar_one_or_none()
        if fetch_url is not None:
            candidates.append(str(fetch_url))
    candidates.extend(
        [
            discovery.get("catalog_url") if isinstance(discovery, dict) else None,
            discovery.get("url") if isinstance(discovery, dict) else None,
            document.title,
            source.name,
            source.url,
        ]
    )
    return candidates


def _stamp_live_portal_source_kind(releases: list[NormalizedRelease]) -> None:
    """Mark OCP-identity live portal loads so archive cannot demote fresher rows."""
    for release in releases:
        if release.tender is not None:
            tender_meta = dict(release.tender.meta or {})
            tender_meta["source_kind"] = "live_portal"
            release.tender.meta = tender_meta
        for award in release.awards:
            award_meta = dict(award.meta or {})
            award_meta["source_kind"] = "live_portal"
            award.meta = award_meta
        for contract in release.contracts:
            contract_meta = dict(contract.meta or {})
            contract_meta["source_kind"] = "live_portal"
            contract.meta = contract_meta


def load_ocds_package(
    connection: Connection,
    package: dict[str, Any],
    *,
    document_id: UUID,
    method_version: str,
    identity: LoadIdentity = "legacy",
) -> dict[str, Any]:
    extraction = create_extraction(
        connection,
        ExtractionCreate(
            document_id=document_id,
            method="json",
            method_version=method_version,
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload=package,
            content_type="application/json",
            content_type_conf=1.0,
            status="parsed",
        ),
    )
    base_provenance = ProvenanceContext(
        document_id=document_id,
        extraction_id=extraction.id,
        method="json",
        derivation="extracted",
        confidence=1.0,
    )
    releases = normalize_ocds_document(package)
    if identity == "ocp":
        _stamp_live_portal_source_kind(releases)
    tenders = 0
    parties = 0
    awards = 0
    contracts = 0
    awards_skipped = 0
    contracts_skipped = 0
    for release in releases:
        page = None
        if release.tender is not None and isinstance(release.tender.meta, dict):
            raw_page = release.tender.meta.get("page")
            if isinstance(raw_page, int):
                page = raw_page
        provenance = (
            base_provenance.model_copy(update={"page": page})
            if page is not None
            else base_provenance
        )
        result = load_normalized_release(
            connection, release, provenance=provenance, identity=identity
        )
        tenders += result.tenders_upserted
        parties += result.parties_upserted
        awards += len(result.award_ids)
        contracts += len(result.contract_ids)
        awards_skipped += result.awards_skipped
        contracts_skipped += result.contracts_skipped
    if awards_skipped or contracts_skipped:
        logger.warning(
            "OCDS package skipped rows document_id=%s awards_skipped=%s contracts_skipped=%s",
            document_id,
            awards_skipped,
            contracts_skipped,
        )
    return {
        "extraction_id": str(extraction.id),
        "release_count": len(releases),
        "tenders_upserted": tenders,
        "parties_upserted": parties,
        "awards_upserted": awards,
        "contracts_upserted": contracts,
        "awards_skipped": awards_skipped,
        "contracts_skipped": contracts_skipped,
    }


def convert_budget_pdf(data: bytes) -> dict[str, Any]:
    with NamedTemporaryFile(suffix=".pdf") as tmp:
        tmp.write(data)
        tmp.flush()
        converted = DocumentConverter().convert(tmp.name)
        return converted.document.export_to_dict()


def _document_role_for_load(connection: Connection, document_id: UUID) -> DocumentRole:
    document = get_document(connection, document_id)
    fetch_url = None
    if document.first_fetch_id is not None:
        fetch_url = connection.execute(
            text("SELECT url FROM fetch_records WHERE id = :id"),
            {"id": document.first_fetch_id},
        ).scalar_one_or_none()
    meta = document.meta if isinstance(document.meta, dict) else {}
    discovery = meta.get("discovery") if isinstance(meta.get("discovery"), dict) else {}
    catalog_url = None
    if isinstance(discovery, dict):
        raw = discovery.get("catalog_url") or discovery.get("url")
        catalog_url = str(raw) if raw else None
    role = classify_appropriation_document(
        title=document.title,
        fetch_url=str(fetch_url) if fetch_url is not None else None,
        catalog_url=catalog_url,
    )
    logger.info(
        "appropriation document choice document_id=%s title=%s role=%s",
        document_id,
        document.title,
        role,
    )
    return role


def load_budget_pdf(
    connection: Connection,
    data: bytes,
    *,
    document_id: UUID,
    method_version: str,
    fiscal_year: int,
    max_rows: int | None,
    docling_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if docling_override is not None:
        docling_dict = docling_override
    else:
        docling_dict = convert_budget_pdf(data)

    document_role = _document_role_for_load(connection, document_id)
    mapped = map_docling_dict_to_budget_result(
        docling_dict,
        fiscal_year=fiscal_year,
        max_rows=max_rows,
        document_id=document_id,
        document_role=document_role,
    )
    lines = mapped.lines
    skipped_rows = [item.model_dump() for item in mapped.skipped]
    table_stats = [item.model_dump() for item in mapped.tables]
    if skipped_rows:
        logger.info(
            "budget amount rows skipped document_id=%s count=%s",
            document_id,
            len(skipped_rows),
        )
    extraction = create_extraction(
        connection,
        ExtractionCreate(
            document_id=document_id,
            method="pdf_table",
            method_version=method_version,
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={
                "fiscal_year": fiscal_year,
                "line_count": len(lines),
                "skipped_rows": skipped_rows,
                "tables": table_stats,
                "document_role": document_role,
            },
            content_type="application/pdf",
            content_type_conf=1.0,
            status="parsed",
        ),
    )
    provenance = ProvenanceContext(
        document_id=document_id,
        extraction_id=extraction.id,
        method="pdf_table",
        derivation="extracted",
        confidence=1.0,
    )
    loaded = load_budget_lines(
        connection,
        lines,
        provenance=provenance,
        document_role=document_role,
        fiscal_year=fiscal_year,
    )
    return {
        "extraction_id": str(extraction.id),
        "fiscal_year": fiscal_year,
        "document_role": document_role,
        "budget_lines_skipped": len(skipped_rows),
        "skipped_rows": skipped_rows,
        **loaded,
    }


def run_normalize_load_for_document(
    connection: Connection,
    document_id: UUID,
    *,
    minio_client: Minio,
    bucket: str,
    settings: Settings | None = None,
    max_rows: int | None = None,
    data_override: bytes | None = None,
    docling_override: dict[str, Any] | None = None,
    fiscal_year_override: int | None = None,
) -> dict[str, Any]:
    config = settings or load_settings()
    row_cap = config.normalize_load_max_rows if max_rows is None else max_rows
    document = get_document(connection, document_id)
    source = get_source(connection, document.source_id)
    adapter = adapter_for_source(source_url=source.url, document_format=document.format)
    if adapter is None:
        return {
            "skipped": True,
            "reason": "no_adapter",
            "document_id": str(document_id),
            "source_id": str(source.id),
        }

    data = (
        data_override
        if data_override is not None
        else fetch_raw_bytes(minio_client, bucket, document.archive_key)
    )

    if adapter.load_kind == "budget":
        year = fiscal_year_override or infer_fiscal_year(
            *_fiscal_year_candidates(connection, document, source)
        )
        if year is None:
            return {
                "skipped": True,
                "reason": "fiscal_year_unknown",
                "document_id": str(document_id),
                "source_id": str(source.id),
            }
        converted = docling_override
        if converted is None:
            try:
                converted = convert_budget_pdf(data)
            except Exception as exc:
                logger.warning(
                    "budget pdf conversion failed document_id=%s error=%s",
                    document_id,
                    exc,
                )
                return {
                    "skipped": True,
                    "reason": "pdf_processing_failed",
                    "document_id": str(document_id),
                    "source_id": str(source.id),
                    "byte_length": len(data),
                    "error": str(exc),
                }
        loaded = load_budget_pdf(
            connection,
            data,
            document_id=document.id,
            method_version=adapter.method_version,
            fiscal_year=year,
            max_rows=row_cap,
            docling_override=converted,
        )
        return {
            "skipped": False,
            "adapter_id": adapter.adapter_id,
            "method_version": adapter.method_version,
            "document_id": str(document.id),
            "source_id": str(source.id),
            **loaded,
        }

    if adapter.to_package is None:
        return {
            "skipped": True,
            "reason": "no_package_converter",
            "document_id": str(document_id),
            "source_id": str(source.id),
        }
    package = adapter.to_package(data, max_rows=row_cap)
    loaded = load_ocds_package(
        connection,
        package,
        document_id=document.id,
        method_version=adapter.method_version,
        identity=adapter.identity,
    )
    return {
        "skipped": False,
        "adapter_id": adapter.adapter_id,
        "method_version": adapter.method_version,
        "document_id": str(document.id),
        "source_id": str(source.id),
        **loaded,
    }
