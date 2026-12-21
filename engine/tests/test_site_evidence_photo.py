"""Published-only sighting photo read (spec 0065)."""

from __future__ import annotations

from collections.abc import Generator
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.api.app import app
from naijaledger.api.deps import get_connection
from naijaledger.archive.storage import content_hash
from naijaledger.finance.models import PartyCreate
from naijaledger.finance.service import create_party
from naijaledger.finance.site_evidence_upload import (
    load_published_sighting_photo,
    seed_fixture_sightings,
    submit_site_evidence,
)


def _png(color: tuple[int, int, int] = (10, 20, 30)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (2, 2), color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def api_client(db_connection: Connection) -> Generator[TestClient, None, None]:
    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    app.dependency_overrides[get_connection] = _override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def _seed_award(connection: Connection) -> str:
    agency = create_party(
        connection,
        PartyCreate(party_type="agency", canonical_name="Photo Agency"),
    )
    supplier = create_party(
        connection,
        PartyCreate(party_type="company", canonical_name="Photo Supplier"),
    )
    tender_id = connection.execute(
        text(
            """
            INSERT INTO tenders (agency_id, title, currency)
            VALUES (:agency_id, 'Photo tender', 'NGN')
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_id = connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, currency)
            VALUES (:tender_id, :supplier_id, 'NGN')
            RETURNING id
            """
        ),
        {"tender_id": tender_id, "supplier_id": supplier.id},
    ).scalar_one()
    return str(award_id)


def _submit(
    connection: Connection,
    award_id: str,
    stored: dict[str, bytes],
) -> str:
    photo = _png()

    def archive(data: bytes, content_type: str) -> dict[str, object]:
        digest = content_hash(data)
        key = f"sha256/{digest}"
        stored[key] = data
        return {
            "archive_key": key,
            "content_hash": digest,
            "byte_count": len(data),
            "created": True,
        }

    submitted = submit_site_evidence(
        connection,
        award_id=UUID(award_id),
        photo_bytes=photo,
        content_type="image/png",
        device_hash="a" * 32,
        archive=archive,
    )
    return str(submitted.id)


def test_published_photo_returns_bytes_and_content_type(
    api_client: TestClient,
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored: dict[str, bytes] = {}
    award_id = _seed_award(db_connection)
    evidence_id = _submit(db_connection, award_id, stored)
    db_connection.execute(
        text("UPDATE site_evidence SET status = 'published_sighting' WHERE id = :id"),
        {"id": evidence_id},
    )

    def fetch_bytes(archive_key: str) -> bytes:
        return stored[archive_key]

    monkeypatch.setattr(
        "naijaledger.finance.site_evidence_upload._default_fetch_archive",
        fetch_bytes,
    )
    response = api_client.get(f"/v1/site-evidence/{evidence_id}/photo")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert response.content.startswith(b"\x89PNG")
    assert b"device_hash" not in response.content
    assert "device_hash" not in response.headers.get("content-type", "")


@pytest.mark.parametrize("status", ["submitted", "rejected", "hold_escalate"])
def test_unpublished_photo_is_not_found(
    api_client: TestClient,
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
) -> None:
    stored: dict[str, bytes] = {}
    award_id = _seed_award(db_connection)
    evidence_id = _submit(db_connection, award_id, stored)
    db_connection.execute(
        text("UPDATE site_evidence SET status = :status WHERE id = :id"),
        {"id": evidence_id, "status": status},
    )

    def fetch_bytes(archive_key: str) -> bytes:
        return stored[archive_key]

    monkeypatch.setattr(
        "naijaledger.finance.site_evidence_upload._default_fetch_archive",
        fetch_bytes,
    )
    response = api_client.get(f"/v1/site-evidence/{evidence_id}/photo")
    assert response.status_code == 404
    assert "device_hash" not in response.text


def test_unknown_photo_id_is_not_found(api_client: TestClient) -> None:
    response = api_client.get(f"/v1/site-evidence/{uuid4()}/photo")
    assert response.status_code == 404
    assert "device_hash" not in response.text


def test_missing_archive_object_is_not_found(
    api_client: TestClient,
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored: dict[str, bytes] = {}
    award_id = _seed_award(db_connection)
    evidence_id = _submit(db_connection, award_id, stored)
    db_connection.execute(
        text("UPDATE site_evidence SET status = 'published_sighting' WHERE id = :id"),
        {"id": evidence_id},
    )

    def missing(_archive_key: str) -> bytes:
        raise FileNotFoundError("missing")

    monkeypatch.setattr(
        "naijaledger.finance.site_evidence_upload._default_fetch_archive",
        missing,
    )
    response = api_client.get(f"/v1/site-evidence/{evidence_id}/photo")
    assert response.status_code == 404


def test_no_public_bytes_route_keyed_by_document_id(api_client: TestClient) -> None:
    response = api_client.get(f"/v1/documents/{uuid4()}/bytes")
    assert response.status_code == 404
    photo = api_client.get(f"/v1/documents/{uuid4()}/photo")
    assert photo.status_code == 404


def _pin_award(connection: Connection, award_id: str) -> None:
    connection.execute(
        text(
            """
            UPDATE awards
            SET place_lat = 7.621000,
                place_lng = 5.221000,
                place_address = 'Photo place',
                place_confidence = 'manual'
            WHERE id = :id
            """
        ),
        {"id": award_id},
    )


def test_seeded_fixture_photo_is_served(
    api_client: TestClient,
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored: dict[str, bytes] = {}
    award_id = _seed_award(db_connection)
    _pin_award(db_connection, award_id)

    def archive(data: bytes, content_type: str) -> dict[str, object]:
        digest = content_hash(data)
        key = f"sha256/{digest}"
        stored[key] = data
        return {
            "archive_key": key,
            "content_hash": digest,
            "byte_count": len(data),
            "created": True,
        }

    monkeypatch.setattr(
        "naijaledger.finance.site_evidence_upload._default_archive",
        archive,
    )
    ids = seed_fixture_sightings(db_connection, award_id=UUID(award_id))
    assert len(ids) == 3

    def fetch_bytes(archive_key: str) -> bytes:
        return stored[archive_key]

    monkeypatch.setattr(
        "naijaledger.finance.site_evidence_upload._default_fetch_archive",
        fetch_bytes,
    )
    response = api_client.get(f"/v1/site-evidence/{ids[0]}/photo")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert response.content.startswith(b"\x89PNG")
    assert b"device_hash" not in response.content


def test_loader_skips_unpublished_rows(db_connection: Connection) -> None:
    stored: dict[str, bytes] = {}
    award_id = _seed_award(db_connection)
    evidence_id = _submit(db_connection, award_id, stored)
    loaded = load_published_sighting_photo(
        db_connection,
        UUID(evidence_id),
        fetch_bytes=lambda key: stored[key],
    )
    assert loaded is None
