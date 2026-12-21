"""Upsert appropriation budget_lines with provenance (specs 0037, 0066)."""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.extractions.models import ProvenanceEdgeCreate
from naijaledger.extractions.service import create_provenance_edge, find_provenance_edge
from naijaledger.finance.budget_document import DocumentRole, classify_appropriation_document
from naijaledger.finance.budget_map import MAPPER_VERSION, NormalizedBudgetLine, number_column_value
from naijaledger.finance.ocds_models import ProvenanceContext

logger = logging.getLogger("naijaledger.finance.budget_load")


def line_meta(line: NormalizedBudgetLine) -> dict[str, Any]:
    return {
        "unit_scale": line.unit_scale,
        "amount_header": line.amount_header,
        "row_class": line.row_class,
        "source_document_id": (
            str(line.source_document_id) if line.source_document_id is not None else None
        ),
        "source_row_key": line.source_row_key,
        "document_role": line.document_role,
        "status": line.status,
        "mapper_version": MAPPER_VERSION,
    }


def _upsert_agency(connection: Connection, name: str) -> UUID:
    existing = connection.execute(
        text(
            """
            SELECT id FROM parties
            WHERE party_type = 'agency'
              AND lower(canonical_name) = lower(:name)
            """
        ),
        {"name": name},
    ).first()
    if existing is not None:
        return UUID(str(existing.id))
    inserted = connection.execute(
        text(
            """
            INSERT INTO parties (party_type, canonical_name, aliases, identifiers)
            VALUES ('agency', :name, CAST(:aliases AS text[]), CAST(:identifiers AS jsonb))
            RETURNING id
            """
        ),
        {"name": name, "aliases": "{}", "identifiers": "{}"},
    ).scalar_one()
    return UUID(str(inserted))


def _link_budget_line(
    connection: Connection,
    provenance: ProvenanceContext,
    *,
    budget_line_id: UUID,
) -> None:
    existing = find_provenance_edge(
        connection,
        extraction_id=provenance.extraction_id,
        subject_type="budget_line",
        subject_id=budget_line_id,
    )
    if existing is not None:
        return
    create_provenance_edge(
        connection,
        ProvenanceEdgeCreate(
            document_id=provenance.document_id,
            extraction_id=provenance.extraction_id,
            method=provenance.method,
            derivation=provenance.derivation,
            confidence=provenance.confidence,
            page=provenance.page,
            region=provenance.region,
            subject_type="budget_line",
            subject_id=budget_line_id,
        ),
    )


def _page_provenance(
    provenance: ProvenanceContext,
    line: NormalizedBudgetLine,
) -> ProvenanceContext:
    return ProvenanceContext(
        document_id=provenance.document_id,
        extraction_id=provenance.extraction_id,
        method=provenance.method,
        derivation=provenance.derivation,
        confidence=provenance.confidence,
        page=line.page if line.page is not None else provenance.page,
        region=provenance.region,
    )


def _document_ids_for_line(connection: Connection, line_id: UUID) -> set[UUID]:
    rows = connection.execute(
        text(
            """
            SELECT DISTINCT document_id
            FROM provenance_edges
            WHERE subject_type = 'budget_line' AND subject_id = :id
            """
        ),
        {"id": line_id},
    ).all()
    return {UUID(str(row.document_id)) for row in rows}


def _merge_meta(existing: Any, updates: dict[str, Any]) -> dict[str, Any]:
    base = dict(existing) if isinstance(existing, dict) else {}
    base.update(updates)
    return base


def _write_meta(connection: Connection, line_id: UUID, meta: dict[str, Any]) -> None:
    connection.execute(
        text(
            """
            UPDATE budget_lines
            SET meta = CAST(:meta AS jsonb), updated_at = now()
            WHERE id = :id
            """
        ),
        {"id": line_id, "meta": json.dumps(meta)},
    )


def _document_catalog(connection: Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        text(
            """
            SELECT
                d.id,
                d.title,
                fr.url AS fetch_url,
                d.meta
            FROM documents d
            JOIN fetch_records fr ON fr.id = d.first_fetch_id
            """
        )
    ).all()
    catalog: list[dict[str, Any]] = []
    for row in rows:
        meta = row.meta if isinstance(row.meta, dict) else {}
        discovery = meta.get("discovery") if isinstance(meta.get("discovery"), dict) else {}
        catalog_url = None
        if isinstance(discovery, dict):
            raw = discovery.get("catalog_url") or discovery.get("url")
            catalog_url = str(raw) if raw else None
        catalog.append(
            {
                "id": UUID(str(row.id)),
                "title": row.title,
                "fetch_url": row.fetch_url,
                "catalog_url": catalog_url,
                "role": classify_appropriation_document(
                    title=row.title,
                    fetch_url=row.fetch_url,
                    catalog_url=catalog_url,
                ),
            }
        )
    return catalog


def mark_comparison_leftovers(connection: Connection, *, fiscal_year: int) -> int:
    """Mark bill and as-passed leftovers comparison, including dual-linked rows."""
    catalog = {item["id"]: item for item in _document_catalog(connection)}
    comparison_ids = {doc_id for doc_id, item in catalog.items() if item["role"] == "comparison"}
    if not comparison_ids:
        return 0
    rows = connection.execute(
        text(
            """
            SELECT bl.id, bl.meta
            FROM budget_lines bl
            WHERE bl.fiscal_year = :fiscal_year
              AND bl.jurisdiction = 'federal'
            """
        ),
        {"fiscal_year": fiscal_year},
    ).all()
    marked = 0
    for row in rows:
        line_id = UUID(str(row.id))
        linked = _document_ids_for_line(connection, line_id)
        if not linked.intersection(comparison_ids):
            continue
        meta = _merge_meta(
            row.meta,
            {
                "document_role": "comparison",
                "status": "active",
            },
        )
        if meta.get("document_role") == "comparison" and (
            isinstance(row.meta, dict) and row.meta.get("document_role") == "comparison"
        ):
            continue
        _write_meta(connection, line_id, meta)
        marked += 1
    if marked:
        logger.info(
            "appropriation comparison leftovers marked fiscal_year=%s count=%s",
            fiscal_year,
            marked,
        )
    return marked


def _earlier_rows_for_document(
    connection: Connection,
    *,
    document_id: UUID,
    fiscal_year: int,
) -> list[Any]:
    return list(
        connection.execute(
            text(
                """
                SELECT DISTINCT
                    bl.id, bl.agency_id, bl.code, bl.description, bl.allocated_amount,
                    bl.jurisdiction, bl.meta
                FROM budget_lines bl
                JOIN provenance_edges pe
                  ON pe.subject_type = 'budget_line' AND pe.subject_id = bl.id
                WHERE pe.document_id = :document_id
                  AND bl.fiscal_year = :fiscal_year
                """
            ),
            {"document_id": document_id, "fiscal_year": fiscal_year},
        ).all()
    )


def _corrected_office_row(
    connection: Connection,
    line: NormalizedBudgetLine,
    provenance: ProvenanceContext,
) -> UUID | None:
    page = line.page if line.page is not None else provenance.page
    if page is None or number_column_value(line.agency_name):
        return None
    joined = f"{line.code} {line.agency_name}"
    matches = connection.execute(
        text(
            """
            SELECT DISTINCT bl.id, p.canonical_name
            FROM budget_lines bl
            JOIN parties p ON p.id = bl.agency_id
            JOIN provenance_edges pe
              ON pe.subject_type = 'budget_line'
             AND pe.subject_id = bl.id
            WHERE pe.document_id = :document_id
              AND pe.page = :page
              AND bl.fiscal_year = :fiscal_year
              AND bl.jurisdiction = :jurisdiction
              AND (
                bl.code = :code
                OR bl.code = :joined
                OR bl.code = :agency_name
              )
            """
        ),
        {
            "document_id": provenance.document_id,
            "page": page,
            "fiscal_year": line.fiscal_year,
            "jurisdiction": line.jurisdiction,
            "code": line.code,
            "joined": joined,
            "agency_name": line.agency_name,
        },
    ).all()
    shifted = [row for row in matches if number_column_value(str(row.canonical_name))]
    if len(shifted) != 1:
        return None
    return UUID(str(shifted[0].id))


def _row_by_source_key(
    connection: Connection,
    source_row_key: str,
    *,
    document_role: DocumentRole,
) -> UUID | None:
    if not source_row_key:
        return None
    row = connection.execute(
        text(
            """
            SELECT id FROM budget_lines
            WHERE meta->>'source_row_key' = :source_row_key
              AND COALESCE(meta->>'status', 'active') = 'active'
              AND COALESCE(meta->>'document_role', :document_role) = :document_role
            """
        ),
        {"source_row_key": source_row_key, "document_role": document_role},
    ).first()
    if row is None:
        return None
    return UUID(str(row.id))


def _canonical_or_role_natural_key(
    connection: Connection,
    *,
    fiscal_year: int,
    agency_id: UUID,
    code: str,
    jurisdiction: str,
    document_role: DocumentRole,
) -> list[UUID]:
    rows = connection.execute(
        text(
            """
            SELECT id FROM budget_lines
            WHERE fiscal_year = :fiscal_year
              AND agency_id = :agency_id
              AND code = :code
              AND jurisdiction = :jurisdiction
              AND COALESCE(meta->>'status', 'active') = 'active'
              AND COALESCE(meta->>'document_role', :document_role) = :document_role
            """
        ),
        {
            "fiscal_year": fiscal_year,
            "agency_id": agency_id,
            "code": code,
            "jurisdiction": jurisdiction,
            "document_role": document_role,
        },
    ).all()
    return [UUID(str(row.id)) for row in rows]


def _update_line_row(
    connection: Connection,
    *,
    line_id: UUID,
    agency_id: UUID,
    line: NormalizedBudgetLine,
) -> None:
    connection.execute(
        text(
            """
            UPDATE budget_lines
            SET agency_id = :agency_id,
                code = :code,
                description = :description,
                allocated_amount = :allocated_amount,
                meta = CAST(:meta AS jsonb),
                updated_at = now()
            WHERE id = :id
            """
        ),
        {
            "id": line_id,
            "agency_id": agency_id,
            "code": line.code,
            "description": line.description,
            "allocated_amount": line.allocated_amount,
            "meta": json.dumps(line_meta(line)),
        },
    )


def _insert_line_row(
    connection: Connection,
    *,
    agency_id: UUID,
    line: NormalizedBudgetLine,
) -> UUID:
    row_id = connection.execute(
        text(
            """
            INSERT INTO budget_lines (
                fiscal_year, agency_id, code, description,
                allocated_amount, currency, jurisdiction, region, meta
            ) VALUES (
                :fiscal_year, :agency_id, :code, :description,
                :allocated_amount, 'NGN', :jurisdiction, NULL,
                CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "fiscal_year": line.fiscal_year,
            "agency_id": agency_id,
            "code": line.code,
            "description": line.description,
            "allocated_amount": line.allocated_amount,
            "jurisdiction": line.jurisdiction,
            "meta": json.dumps(line_meta(line)),
        },
    ).scalar_one()
    return UUID(str(row_id))


def upsert_budget_line(
    connection: Connection,
    line: NormalizedBudgetLine,
    *,
    provenance: ProvenanceContext | None = None,
) -> UUID:
    if line.source_document_id is None and provenance is not None:
        line = line.model_copy(update={"source_document_id": provenance.document_id})
    agency_id = _upsert_agency(connection, line.agency_name)
    matched_id: UUID | None = None
    if provenance is not None:
        matched_id = _corrected_office_row(connection, line, provenance)
        if matched_id is not None:
            linked = _document_ids_for_line(connection, matched_id)
            if linked - {provenance.document_id}:
                matched_id = None
    if matched_id is None:
        matched_id = _row_by_source_key(
            connection,
            line.source_row_key,
            document_role=line.document_role,
        )
    if matched_id is None:
        natural = _canonical_or_role_natural_key(
            connection,
            fiscal_year=line.fiscal_year,
            agency_id=agency_id,
            code=line.code,
            jurisdiction=line.jurisdiction,
            document_role=line.document_role,
        )
        if provenance is not None:
            only_this: list[UUID] = []
            for candidate in natural:
                linked = _document_ids_for_line(connection, candidate)
                if linked and linked <= {provenance.document_id}:
                    only_this.append(candidate)
            if len(only_this) == 1:
                existing_key = connection.execute(
                    text("SELECT meta->>'source_row_key' FROM budget_lines WHERE id = :id"),
                    {"id": only_this[0]},
                ).scalar_one()
                if not existing_key or existing_key == line.source_row_key:
                    matched_id = only_this[0]
            elif len(natural) == 1 and not _document_ids_for_line(connection, natural[0]):
                matched_id = natural[0]
        elif len(natural) == 1:
            matched_id = natural[0]
    if matched_id is not None:
        taken = connection.execute(
            text(
                """
                SELECT id FROM budget_lines
                WHERE fiscal_year = :fiscal_year
                  AND agency_id = :agency_id
                  AND code = :code
                  AND jurisdiction = :jurisdiction
                  AND id <> :id
                  AND COALESCE(meta->>'status', 'active') = 'active'
                  AND COALESCE(meta->>'document_role', :document_role) = :document_role
                """
            ),
            {
                "fiscal_year": line.fiscal_year,
                "agency_id": agency_id,
                "code": line.code,
                "jurisdiction": line.jurisdiction,
                "id": matched_id,
                "document_role": line.document_role,
            },
        ).first()
        if taken is not None:
            return matched_id
        _update_line_row(connection, line_id=matched_id, agency_id=agency_id, line=line)
        row = matched_id
    else:
        row = _insert_line_row(connection, agency_id=agency_id, line=line)
    if provenance is not None:
        _link_budget_line(connection, _page_provenance(provenance, line), budget_line_id=row)
    return row


def _mark_superseded(connection: Connection, line_id: UUID, existing_meta: Any) -> None:
    meta = _merge_meta(existing_meta, {"status": "superseded"})
    _write_meta(connection, line_id, meta)


def load_budget_lines(
    connection: Connection,
    lines: list[NormalizedBudgetLine],
    *,
    provenance: ProvenanceContext,
    document_role: DocumentRole = "authoritative",
    fiscal_year: int | None = None,
) -> dict[str, Any]:
    year = fiscal_year
    if year is None and lines:
        year = lines[0].fiscal_year
    if not lines:
        logger.warning(
            "appropriation reload skipped empty remap document_id=%s fiscal_year=%s",
            provenance.document_id,
            year,
        )
        return {
            "budget_lines_upserted": 0,
            "budget_line_ids": [],
            "budget_lines_superseded": 0,
            "comparison_leftovers_marked": 0,
            "dual_linked_marked_comparison": 0,
            "reload_skipped": True,
            "reload_skip_reason": "empty_remap",
        }
    comparison_marked = 0
    if year is not None:
        comparison_marked = mark_comparison_leftovers(connection, fiscal_year=year)

    earlier = (
        _earlier_rows_for_document(
            connection,
            document_id=provenance.document_id,
            fiscal_year=year,
        )
        if year is not None
        else []
    )
    earlier_only: dict[UUID, Any] = {}
    dual_linked = 0
    for row in earlier:
        line_id = UUID(str(row.id))
        linked = _document_ids_for_line(connection, line_id)
        if linked <= {provenance.document_id}:
            earlier_only[line_id] = row
            continue
        if document_role == "authoritative":
            meta = _merge_meta(row.meta, {"document_role": "comparison", "status": "active"})
            _write_meta(connection, line_id, meta)
            dual_linked += 1

    ids: list[UUID] = []
    kept: set[UUID] = set()
    for line in lines:
        prepared = line.model_copy(
            update={
                "document_role": document_role,
                "status": "active",
                "source_document_id": provenance.document_id,
            }
        )
        row_id = upsert_budget_line(connection, prepared, provenance=provenance)
        ids.append(row_id)
        kept.add(row_id)

    superseded = 0
    for line_id, row in earlier_only.items():
        if line_id in kept:
            continue
        _mark_superseded(connection, line_id, row.meta)
        superseded += 1

    logger.info(
        "appropriation reload document_id=%s role=%s rows_written=%s "
        "superseded=%s comparison_marked=%s dual_linked=%s leftover_previous=%s",
        provenance.document_id,
        document_role,
        len(ids),
        superseded,
        comparison_marked,
        dual_linked,
        len(earlier_only),
    )
    return {
        "budget_lines_upserted": len(ids),
        "budget_line_ids": [str(item) for item in ids],
        "budget_lines_superseded": superseded,
        "comparison_leftovers_marked": comparison_marked,
        "dual_linked_marked_comparison": dual_linked,
    }
