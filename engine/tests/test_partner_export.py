"""Partner export API tests (spec 0025 / E9.3)."""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.anomaly.models import FlagDraft
from naijaledger.anomaly.service import dismiss_flag, upsert_open_flag
from naijaledger.api.app import create_app
from naijaledger.api.deps import get_connection
from naijaledger.api.rate_limit import is_rate_limit_exempt
from naijaledger.config import Settings
from naijaledger.documents.service import upsert_document_from_fetch
from naijaledger.fetch.service import create_fetch_record
from naijaledger.finance.models import PartyCreate
from naijaledger.finance.service import create_party
from naijaledger.finance.site_evidence import DEVICE_HASH_MIN_LEN, set_award_place
from naijaledger.seeds.catalog import SEED_ADDED_BY
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import create_source

TOKEN = "partner-test-token-xyz"


def _client(
    db_connection: Connection,
    **settings_overrides: object,
) -> TestClient:
    settings = Settings(
        api_rate_limit_enabled=True,
        api_rate_limit_per_minute=60,
        api_partner_export_tokens=[TOKEN],
        api_partner_export_per_minute=300,
        api_cors_origins=["http://localhost:5174"],
    ).model_copy(update=settings_overrides)
    application = create_app(settings)

    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    application.dependency_overrides[get_connection] = _override
    return TestClient(application)


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_export_requires_auth(db_connection: Connection) -> None:
    client = _client(db_connection)
    assert client.get("/v1/export/parties").status_code == 401
    bad = client.get("/v1/export/flags", headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401


def test_export_disabled_when_no_tokens(db_connection: Connection) -> None:
    client = _client(db_connection, api_partner_export_tokens=[])
    for path in ("/v1/export/parties", "/v1/export/flags", "/v1/export/sources"):
        assert client.get(path, headers=_auth()).status_code == 401


def test_export_parties_ndjson_and_json(db_connection: Connection) -> None:
    create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Export Agency"),
    )
    client = _client(db_connection)
    nd = client.get("/v1/export/parties", headers=_auth())
    assert nd.status_code == 200
    assert "ndjson" in nd.headers.get("content-type", "")
    lines = [json.loads(line) for line in nd.text.strip().splitlines() if line]
    assert len(lines) == 1
    assert "meta" not in lines[0]
    assert "identifiers" not in lines[0]
    assert "added_by" not in lines[0]

    js = client.get("/v1/export/parties", headers=_auth(), params={"format": "json"})
    assert js.status_code == 200
    body = js.json()
    assert "items" in body
    assert "next_cursor" in body
    assert len(body["items"]) == 1


def test_export_cursor_pagination(db_connection: Connection) -> None:
    for i in range(3):
        create_party(
            db_connection,
            PartyCreate(party_type="company", canonical_name=f"Firm {i}"),
        )
    client = _client(db_connection)
    first = client.get("/v1/export/parties", headers=_auth(), params={"limit": 2})
    assert first.status_code == 200
    cursor = first.headers.get("x-next-cursor")
    assert cursor
    ids1 = {json.loads(line)["id"] for line in first.text.strip().splitlines()}
    second = client.get(
        "/v1/export/parties",
        headers=_auth(),
        params={"limit": 2, "cursor": cursor},
    )
    assert second.status_code == 200
    ids2 = {json.loads(line)["id"] for line in second.text.strip().splitlines()}
    assert ids1.isdisjoint(ids2)
    assert len(ids1 | ids2) == 3


def test_export_invalid_cursor(db_connection: Connection) -> None:
    client = _client(db_connection)
    assert (
        client.get(
            "/v1/export/parties",
            headers=_auth(),
            params={"cursor": "not-a-cursor"},
        ).status_code
        == 422
    )


def test_export_flags_open_only(db_connection: Connection) -> None:
    open_flag = upsert_open_flag(
        db_connection,
        FlagDraft(
            subject_type="contract",
            subject_id=uuid4(),
            rule="single_bidder",
            severity="high",
            evidence={"summary": "one bidder"},
            created_by="system:test",
        ),
    )
    assert open_flag is not None
    dismissed = upsert_open_flag(
        db_connection,
        FlagDraft(
            subject_type="contract",
            subject_id=uuid4(),
            rule="price_outlier",
            severity="medium",
            evidence={"summary": "outlier"},
            created_by="system:test",
        ),
    )
    assert dismissed is not None
    dismiss_flag(db_connection, dismissed.id, reviewed_by="human:test")

    client = _client(db_connection)
    response = client.get("/v1/export/flags", headers=_auth(), params={"format": "json"})
    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["items"]}
    assert str(open_flag.id) in ids
    assert str(dismissed.id) not in ids


def test_export_awards_includes_place_and_sightings(db_connection: Connection) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Export Pin Agency"),
    )
    supplier = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Export Pin Supplier"),
    )
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, method, value_amount)
            VALUES ('ocds-export-pin-1', :agency_id, 'Clinic works', 'open', 500000)
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_id = db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount)
            VALUES (:tender_id, :supplier_id, 450000)
            RETURNING id
            """
        ),
        {"tender_id": tender_id, "supplier_id": supplier.id},
    ).scalar_one()
    set_award_place(
        db_connection,
        award_id=award_id,
        lat=7.621,
        lng=5.221,
        address="Ado-Ekiti clinic",
        confidence="manual",
    )
    source = create_source(
        db_connection,
        SourceCreate(
            name="fixture-site-evidence-export",
            jurisdiction="state",
            category="procurement",
            url="https://example.test/photo",
            fetch_method="manual",
            format="image",
            added_by=SEED_ADDED_BY,
        ),
    )
    doc_ids = []
    when = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    for i in range(3):
        sha = f"{i:064d}"
        fetch = create_fetch_record(
            db_connection,
            source_id=source.id,
            url=source.url,
            requested_at=when,
            status_code=200,
            ok=True,
            byte_count=12,
            sha256=sha,
            headers={"content-type": "image/jpeg"},
            error=None,
            archive_key=f"sha256/{sha}",
        )
        doc = upsert_document_from_fetch(
            db_connection,
            source_id=source.id,
            first_fetch_id=fetch.id,
            sha256=sha,
            format="image",
            archive_key=f"sha256/{sha}",
        )
        doc_ids.append(doc["document_id"])
    # Two rows same device + one other → distinct count 2 (not corroborated)
    hash_a = "1" * DEVICE_HASH_MIN_LEN
    hash_b = "2" * DEVICE_HASH_MIN_LEN
    for doc_id, device in (
        (doc_ids[0], hash_a),
        (doc_ids[1], hash_a),
        (doc_ids[2], hash_b),
    ):
        db_connection.execute(
            text(
                """
                INSERT INTO site_evidence (
                    award_id, document_id, device_hash, status
                )
                VALUES (:award_id, :document_id, :device_hash, 'published_sighting')
                """
            ),
            {
                "award_id": award_id,
                "document_id": doc_id,
                "device_hash": device,
            },
        )

    client = _client(db_connection)
    response = client.get("/v1/export/awards", headers=_auth(), params={"format": "json"})
    assert response.status_code == 200
    items = response.json()["items"]
    match = next(item for item in items if item["id"] == str(award_id))
    assert match["place_lat"] == pytest.approx(7.621)
    assert match["place_lng"] == pytest.approx(5.221)
    assert match["place_address"] == "Ado-Ekiti clinic"
    assert match["place_confidence"] == "manual"
    assert match["community_sightings_devices"] == 2
    assert match["corroborated_sightings"] is False


def test_partner_rate_limit_and_export_exempt_from_ip(
    db_connection: Connection,
) -> None:
    assert is_rate_limit_exempt("/v1/export/parties")
    client = _client(db_connection, api_partner_export_per_minute=2)
    assert client.get("/v1/export/parties", headers=_auth()).status_code == 200
    assert client.get("/v1/export/parties", headers=_auth()).status_code == 200
    limited = client.get("/v1/export/parties", headers=_auth())
    assert limited.status_code == 429
    # Public IP budget still works independently.
    assert client.get("/v1/parties").status_code == 200
