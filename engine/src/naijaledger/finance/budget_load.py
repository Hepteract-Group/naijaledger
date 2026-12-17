"""Upsert appropriation budget_lines with provenance (spec 0037)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.extractions.models import ProvenanceEdgeCreate
from naijaledger.extractions.service import create_provenance_edge, find_provenance_edge
from naijaledger.finance.budget_map import NormalizedBudgetLine, number_column_value
from naijaledger.finance.ocds_models import ProvenanceContext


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


def upsert_budget_line(
    connection: Connection,
    line: NormalizedBudgetLine,
    *,
    provenance: ProvenanceContext | None = None,
) -> UUID:
    agency_id = _upsert_agency(connection, line.agency_name)
    if provenance is not None:
        existing_id = _corrected_office_row(connection, line, provenance)
        if existing_id is not None:
            taken = connection.execute(
                text(
                    """
                    SELECT id FROM budget_lines
                    WHERE fiscal_year = :fiscal_year
                      AND agency_id = :agency_id
                      AND code = :code
                      AND jurisdiction = :jurisdiction
                      AND id <> :id
                    """
                ),
                {
                    "fiscal_year": line.fiscal_year,
                    "agency_id": agency_id,
                    "code": line.code,
                    "jurisdiction": line.jurisdiction,
                    "id": existing_id,
                },
            ).first()
            if taken is not None:
                return existing_id
            connection.execute(
                text(
                    """
                    UPDATE budget_lines
                    SET agency_id = :agency_id,
                        code = :code,
                        description = :description,
                        allocated_amount = :allocated_amount,
                        updated_at = now()
                    WHERE id = :id
                    """
                ),
                {
                    "id": existing_id,
                    "agency_id": agency_id,
                    "code": line.code,
                    "description": line.description,
                    "allocated_amount": line.allocated_amount,
                },
            )
            page_prov = ProvenanceContext(
                document_id=provenance.document_id,
                extraction_id=provenance.extraction_id,
                method=provenance.method,
                derivation=provenance.derivation,
                confidence=provenance.confidence,
                page=line.page if line.page is not None else provenance.page,
                region=provenance.region,
            )
            _link_budget_line(connection, page_prov, budget_line_id=existing_id)
            return existing_id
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
            ON CONFLICT ON CONSTRAINT uq_budget_lines_natural DO UPDATE SET
                description = EXCLUDED.description,
                allocated_amount = EXCLUDED.allocated_amount,
                updated_at = now()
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
            "meta": "null",
        },
    ).scalar_one()
    row = UUID(str(row_id))
    if provenance is not None:
        page_prov = ProvenanceContext(
            document_id=provenance.document_id,
            extraction_id=provenance.extraction_id,
            method=provenance.method,
            derivation=provenance.derivation,
            confidence=provenance.confidence,
            page=line.page if line.page is not None else provenance.page,
            region=provenance.region,
        )
        _link_budget_line(connection, page_prov, budget_line_id=row)
    return row


def load_budget_lines(
    connection: Connection,
    lines: list[NormalizedBudgetLine],
    *,
    provenance: ProvenanceContext,
) -> dict[str, Any]:
    ids: list[UUID] = []
    for line in lines:
        ids.append(upsert_budget_line(connection, line, provenance=provenance))
    return {
        "budget_lines_upserted": len(ids),
        "budget_line_ids": [str(item) for item in ids],
    }
