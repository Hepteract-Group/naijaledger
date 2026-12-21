"""Public budget-lines read API tests (spec 0057)."""

from collections.abc import Generator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.api.app import app
from naijaledger.api.deps import get_connection
from naijaledger.api.queries import document_slug_from_url
from naijaledger.extractions.models import ExtractionCreate, ProvenanceEdgeCreate
from naijaledger.extractions.service import create_extraction, create_provenance_edge
from naijaledger.finance.models import PartyCreate
from naijaledger.finance.service import create_party
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source


@pytest.fixture
def api_client(db_connection: Connection) -> Generator[TestClient, None, None]:
    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    app.dependency_overrides[get_connection] = _override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def test_document_slug_strips_download() -> None:
    assert (
        document_slug_from_url(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-bill-details/"
            "2026-appropriation-bill-details/download"
        )
        == "2026-appropriation-bill-details"
    )
    assert document_slug_from_url(None) is None


def _seed_line(
    db_connection: Connection,
    *,
    agency_name: str,
    code: str,
    year: int,
    allocated: int | None,
    description: str | None,
    fetch_url: str,
    page: int,
) -> tuple[str, str]:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name=agency_name),
    )
    source = create_source(
        db_connection,
        SourceCreate(
            name="Budget Office of the Federation — Budget Documents",
            jurisdiction="federal",
            category="budget",
            url=f"https://example.test/budget-office/{uuid4().hex}",
            fetch_method="http",
            format="html",
            added_by="test",
        ),
    )
    approve_source(db_connection, source.id, approved_by="test")
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true,
                :sha, :archive_key
            )
            RETURNING id
            """
        ),
        {
            "source_id": source.id,
            "url": fetch_url,
            "sha": f"sha-{code}",
            "archive_key": f"sha256/sha-{code}",
        },
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, :sha, 'pdf', :archive_key, 'download'
            )
            RETURNING id
            """
        ),
        {
            "source_id": source.id,
            "fetch_id": fetch_id,
            "sha": f"sha-{code}",
            "archive_key": f"sha256/sha-{code}",
        },
    ).scalar_one()
    line_id = db_connection.execute(
        text(
            """
            INSERT INTO budget_lines (
                fiscal_year, agency_id, code, description,
                allocated_amount, currency, jurisdiction, meta
            ) VALUES (
                :year, :agency_id, :code, :description,
                :allocated, 'NGN', 'federal',
                CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "year": year,
            "agency_id": agency.id,
            "code": code,
            "description": description,
            "allocated": allocated,
            "meta": (
                '{"status":"active","document_role":"authoritative",'
                '"row_class":"leaf","unit_scale":1}'
            ),
        },
    ).scalar_one()
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document_id,
            method="pdf_table",
            method_version="test-1",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={"page": page},
            status="parsed",
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="budget_line",
            subject_id=line_id,
            document_id=document_id,
            extraction_id=extraction.id,
            method="pdf_table",
            derivation="extracted",
            confidence=1.0,
            page=page,
        ),
    )
    return str(line_id), str(source.id)


def test_budget_lines_list_detail_and_provenance(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    line_id, source_id = _seed_line(
        db_connection,
        agency_name="NATIONAL SPORTS COMMISSION HQTRS",
        code="0513001001 NATIONAL SPORTS COMMISSION HQTRS",
        year=2026,
        allocated=20_360_296_885_200,
        description=None,
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details/"
            "2026-appropriation-act-details-pdf/download"
        ),
        page=1567,
    )
    older_id, _ = _seed_line(
        db_connection,
        agency_name="Federal Government of Nigeria",
        code="21010102",
        year=2025,
        allocated=484_985_700,
        description="OVER TIME PAYMENTS",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2025-appropriation-act/"
            "2025-appropriation-act/download"
        ),
        page=12,
    )

    empty = api_client.get("/v1/budget-lines", params={"q": "no-such-line"})
    assert empty.status_code == 200
    assert empty.json()["count"] == 0
    assert empty.json()["total"] == 0

    listed = api_client.get("/v1/budget-lines")
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == 2
    assert body["total"] == 2
    assert body["items"][0]["id"] == line_id
    assert body["items"][0]["agency_name"] == "NATIONAL SPORTS COMMISSION HQTRS"
    assert body["items"][0]["allocated_amount"] == 20_360_296_885_200
    assert body["items"][0]["description"] is None
    assert body["items"][0]["revised_amount"] is None
    assert "meta" not in body["items"][0]
    assert body["items"][1]["id"] == older_id

    by_year = api_client.get("/v1/budget-lines", params={"year": 2026})
    assert by_year.json()["count"] == 1
    assert by_year.json()["total"] == 1
    by_doc = api_client.get(
        "/v1/budget-lines",
        params={"document": "2026-appropriation-act-details-pdf"},
    )
    assert by_doc.json()["count"] == 1
    assert by_doc.json()["total"] == 1
    by_source = api_client.get("/v1/budget-lines", params={"source_id": source_id})
    assert by_source.json()["count"] == 1
    assert by_source.json()["total"] == 1
    by_q = api_client.get("/v1/budget-lines", params={"q": "OVER TIME"})
    assert by_q.json()["count"] == 1
    assert by_q.json()["total"] == 1
    listed_agency = listed.json()["items"][0]["agency_id"]
    by_agency = api_client.get("/v1/budget-lines", params={"agency_id": listed_agency})
    assert by_agency.json()["count"] == 1
    assert by_agency.json()["total"] == 1
    by_jurisdiction = api_client.get("/v1/budget-lines", params={"jurisdiction": "federal"})
    assert by_jurisdiction.json()["count"] == 2
    assert by_jurisdiction.json()["total"] == 2

    detail = api_client.get(f"/v1/budget-lines/{line_id}")
    assert detail.status_code == 200
    assert detail.json()["code"] == "0513001001 NATIONAL SPORTS COMMISSION HQTRS"
    assert api_client.get(f"/v1/budget-lines/{uuid4()}").status_code == 404

    provenance = api_client.get(f"/v1/budget-lines/{line_id}/provenance")
    assert provenance.status_code == 200
    prov = provenance.json()
    assert prov["status"] == "present"
    assert prov["edges"][0]["page"] == 1567
    assert prov["documents"][0]["source_url"].endswith("/download")
    assert api_client.get(f"/v1/budget-lines/{uuid4()}/provenance").status_code == 404

    # Second edge on the same line — provenance must keep every page.
    second_doc = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            )
            SELECT d.source_id, d.first_fetch_id, :sha, 'pdf', :archive_key, 'download'
            FROM documents d
            JOIN provenance_edges pe ON pe.document_id = d.id
            WHERE pe.subject_type = 'budget_line' AND pe.subject_id = :line_id
            LIMIT 1
            RETURNING id
            """
        ),
        {
            "sha": "sha-second-edge",
            "archive_key": "sha256/sha-second-edge",
            "line_id": UUID(line_id),
        },
    ).scalar_one()
    second_extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=second_doc,
            method="pdf_table",
            method_version="test-1",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={"page": 1568},
            status="parsed",
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="budget_line",
            subject_id=UUID(line_id),
            document_id=second_doc,
            extraction_id=second_extraction.id,
            method="pdf_table",
            derivation="extracted",
            confidence=1.0,
            page=1568,
        ),
    )
    multi = api_client.get(f"/v1/budget-lines/{line_id}/provenance").json()
    assert multi["edge_count"] == 2
    assert {edge["page"] for edge in multi["edges"]} == {1567, 1568}

    comparison_id, _ = _seed_line(
        db_connection,
        agency_name="DEBT MANAGEMENT OFFICE",
        code="BILL-2",
        year=2026,
        allocated=1_591_226_924_731_000,
        description="TOTAL ALLOCATION",
        fetch_url=(
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-bill-details/"
            "2026-appropriation-bill-details/download"
        ),
        page=829,
    )
    db_connection.execute(
        text(
            """
            UPDATE budget_lines
            SET meta = CAST(:meta AS jsonb)
            WHERE id = :id
            """
        ),
        {
            "id": UUID(comparison_id),
            "meta": '{"status":"active","document_role":"comparison"}',
        },
    )
    listed_after = api_client.get("/v1/budget-lines")
    listed_ids = {item["id"] for item in listed_after.json()["items"]}
    assert comparison_id not in listed_ids
    comparison_detail = api_client.get(f"/v1/budget-lines/{comparison_id}")
    assert comparison_detail.status_code == 200
    comparison_prov = api_client.get(f"/v1/budget-lines/{comparison_id}/provenance")
    assert comparison_prov.status_code == 200

    openapi = api_client.get("/openapi.json")
    paths = openapi.json()["paths"]
    assert "/v1/budget-lines" in paths
    assert "/v1/budget-lines/{budget_line_id}" in paths
    assert "/v1/budget-lines/{budget_line_id}/provenance" in paths
