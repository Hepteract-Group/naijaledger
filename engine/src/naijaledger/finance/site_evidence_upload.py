"""Citizen photo upload → archive + site_evidence quarantine (spec 0054)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID

from PIL import Image, UnidentifiedImageError
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.archive.storage import (
    content_hash,
    create_minio_client,
    fetch_raw_bytes,
    store_raw_bytes,
)
from naijaledger.archive.types import ArchiveStoreResult
from naijaledger.config import Settings, load_settings
from naijaledger.documents.service import upsert_document_from_fetch
from naijaledger.fetch.service import create_fetch_record
from naijaledger.finance.site_evidence import (
    DEVICE_HASH_MIN_LEN,
    EvidenceStatus,
    ModDecision,
    ModerationInput,
    ModerationResult,
    get_award_place,
    run_agent_checklist,
)
from naijaledger.seeds.catalog import SEED_ADDED_BY
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import (
    approve_source,
    create_source,
    get_source_by_url_and_format,
)

SITE_EVIDENCE_SOURCE_URL = "naijaledger://site-evidence/citizen-upload"
SITE_EVIDENCE_SOURCE_NAME = "Citizen site-evidence uploads"
ALLOWED_PHOTO_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
MAX_PHOTO_BYTES = 8_000_000
ArchiveFn = Callable[[bytes, str], ArchiveStoreResult]


class SiteEvidenceUploadError(ValueError):
    """Validation / not-found errors for uploads (map to 4xx)."""


@dataclass(frozen=True)
class SubmittedEvidence:
    id: UUID
    award_id: UUID
    document_id: UUID
    status: EvidenceStatus
    archive_key: str
    content_hash: str


@dataclass(frozen=True)
class PublicSighting:
    id: UUID
    award_id: UUID
    document_id: UUID
    caption: str | None
    capture_lat: float | None
    capture_lng: float | None
    capture_at: datetime | None
    created_at: datetime


def ensure_site_evidence_source(connection: Connection) -> UUID:
    existing = get_source_by_url_and_format(connection, SITE_EVIDENCE_SOURCE_URL, "image")
    if existing is not None:
        if existing.status == "proposed":
            approve_source(connection, existing.id, approved_by=SEED_ADDED_BY)
        return existing.id
    created = create_source(
        connection,
        SourceCreate(
            name=SITE_EVIDENCE_SOURCE_NAME,
            jurisdiction="federal",
            category="other",
            url=SITE_EVIDENCE_SOURCE_URL,
            fetch_method="manual",
            format="image",
            added_by=SEED_ADDED_BY,
            ingest_role="leaf",
        ),
    )
    approve_source(connection, created.id, approved_by=SEED_ADDED_BY)
    return created.id


def validate_photo(data: bytes, content_type: str) -> str:
    if content_type not in ALLOWED_PHOTO_TYPES:
        raise SiteEvidenceUploadError("unsupported_content_type")
    if not data:
        raise SiteEvidenceUploadError("empty_photo")
    if len(data) > MAX_PHOTO_BYTES:
        raise SiteEvidenceUploadError("photo_too_large")
    try:
        with Image.open(BytesIO(data)) as image:
            image.verify()
            fmt = (image.format or "").upper()
    except UnidentifiedImageError as exc:
        raise SiteEvidenceUploadError("invalid_image") from exc
    expected = {
        "image/jpeg": {"JPEG"},
        "image/png": {"PNG"},
        "image/webp": {"WEBP"},
    }[content_type]
    if fmt not in expected:
        raise SiteEvidenceUploadError("content_type_mismatch")
    return content_type


def strip_exif_reencode(data: bytes, content_type: str) -> bytes:
    """Re-encode without EXIF/GPS before WORM archive (spec 0054 privacy)."""
    fmt = {
        "image/jpeg": "JPEG",
        "image/png": "PNG",
        "image/webp": "WEBP",
    }[content_type]
    with Image.open(BytesIO(data)) as image:
        # copy() keeps pixels; clearing info drops EXIF before save.
        cleaned = image.copy()
        cleaned.info.clear()
        out = BytesIO()
        if fmt == "JPEG":
            if cleaned.mode not in ("RGB", "L"):
                cleaned = cleaned.convert("RGB")
            cleaned.save(out, format="JPEG", quality=90)
        else:
            cleaned.save(out, format=fmt)
        return out.getvalue()


def _default_archive(data: bytes, content_type: str) -> ArchiveStoreResult:
    settings = load_settings()
    client = create_minio_client(settings)
    return store_raw_bytes(
        client,
        settings.minio_bucket,
        data,
        content_type=content_type,
        retention_days=settings.minio_retention_days,
    )


def submit_site_evidence(
    connection: Connection,
    *,
    award_id: UUID,
    photo_bytes: bytes,
    content_type: str,
    device_hash: str,
    caption: str | None = None,
    capture_lat: float | None = None,
    capture_lng: float | None = None,
    capture_at: datetime | None = None,
    archive: ArchiveFn | None = None,
    settings: Settings | None = None,
) -> SubmittedEvidence:
    """Archive photo + insert quarantine row. Never auto-publishes."""
    _ = settings
    cleaned_hash = device_hash.strip()
    if len(cleaned_hash) < DEVICE_HASH_MIN_LEN:
        raise SiteEvidenceUploadError("invalid_device_hash")
    if caption is not None and len(caption) > 280:
        raise SiteEvidenceUploadError("caption_too_long")
    if (capture_lat is None) ^ (capture_lng is None):
        raise SiteEvidenceUploadError("capture_lat_lng_pair")

    award_exists = connection.execute(
        text("SELECT 1 FROM awards WHERE id = :id"),
        {"id": award_id},
    ).first()
    if award_exists is None:
        raise SiteEvidenceUploadError("award_not_found")

    validated_type = validate_photo(photo_bytes, content_type.strip().lower())
    cleaned_bytes = strip_exif_reencode(photo_bytes, validated_type)
    archived = (archive or _default_archive)(cleaned_bytes, validated_type)
    source_id = ensure_site_evidence_source(connection)
    when = datetime.now(tz=UTC)
    fetch = create_fetch_record(
        connection,
        source_id=source_id,
        url=f"{SITE_EVIDENCE_SOURCE_URL}/{archived['content_hash']}",
        requested_at=when,
        status_code=201,
        ok=True,
        byte_count=archived["byte_count"],
        sha256=archived["content_hash"],
        headers={"content-type": validated_type},
        error=None,
        archive_key=archived["archive_key"],
    )
    doc = upsert_document_from_fetch(
        connection,
        source_id=source_id,
        first_fetch_id=fetch.id,
        sha256=archived["content_hash"],
        archive_key=archived["archive_key"],
        format="image",
        title="site-evidence photo",
        meta={"origin": "citizen_upload", "content_type": validated_type},
    )
    evidence_id = connection.execute(
        text(
            """
            INSERT INTO site_evidence (
                award_id, document_id, device_hash, caption,
                capture_lat, capture_lng, capture_at, exif_stripped, status
            ) VALUES (
                :award_id, :document_id, :device_hash, :caption,
                :capture_lat, :capture_lng, :capture_at, true, 'submitted'
            )
            RETURNING id
            """
        ),
        {
            "award_id": award_id,
            "document_id": doc["document_id"],
            "device_hash": cleaned_hash,
            "caption": caption,
            "capture_lat": capture_lat,
            "capture_lng": capture_lng,
            "capture_at": capture_at,
        },
    ).scalar_one()
    return SubmittedEvidence(
        id=evidence_id,
        award_id=award_id,
        document_id=doc["document_id"],
        status="submitted",
        archive_key=archived["archive_key"],
        content_hash=archived["content_hash"] or content_hash(cleaned_bytes),
    )


@dataclass(frozen=True)
class PublishedSightingPhoto:
    data: bytes
    content_type: str


def _default_fetch_archive(archive_key: str) -> bytes:
    settings = load_settings()
    client = create_minio_client(settings)
    return fetch_raw_bytes(client, settings.minio_bucket, archive_key)


def _stored_content_type(meta: object) -> str:
    if isinstance(meta, dict):
        value = meta.get("content_type")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "application/octet-stream"


def load_published_sighting_photo(
    connection: Connection,
    evidence_id: UUID,
    *,
    fetch_bytes: Callable[[str], bytes] | None = None,
) -> PublishedSightingPhoto | None:
    """Return archived bytes only for a published sighting. Same miss for every other case."""
    row = connection.execute(
        text(
            """
            SELECT se.status, d.archive_key, d.meta
            FROM site_evidence se
            JOIN documents d ON d.id = se.document_id
            WHERE se.id = :id
            """
        ),
        {"id": evidence_id},
    ).first()
    if row is None or row.status != "published_sighting":
        return None
    archive_key = str(row.archive_key or "").strip()
    if not archive_key:
        return None
    try:
        data = (fetch_bytes or _default_fetch_archive)(archive_key)
    except Exception:  # noqa: BLE001 — unpublished, missing, or unreadable archive is the same public miss
        return None
    if not data:
        return None
    return PublishedSightingPhoto(data=data, content_type=_stored_content_type(row.meta))


def list_published_sightings(
    connection: Connection,
    award_id: UUID,
) -> list[PublicSighting]:
    rows = connection.execute(
        text(
            """
            SELECT id, award_id, document_id, caption,
                   capture_lat, capture_lng, capture_at, created_at
            FROM site_evidence
            WHERE award_id = :award_id
              AND status = 'published_sighting'
            ORDER BY created_at ASC, id ASC
            """
        ),
        {"award_id": award_id},
    ).all()
    return [
        PublicSighting(
            id=row.id,
            award_id=row.award_id,
            document_id=row.document_id,
            caption=row.caption,
            capture_lat=float(row.capture_lat) if row.capture_lat is not None else None,
            capture_lng=float(row.capture_lng) if row.capture_lng is not None else None,
            capture_at=row.capture_at,
            created_at=row.created_at,
        )
        for row in rows
    ]


def get_evidence_row(connection: Connection, evidence_id: UUID) -> dict[str, object] | None:
    row = connection.execute(
        text(
            """
            SELECT id, award_id, document_id, device_hash, caption,
                   capture_lat, capture_lng, capture_at, exif_stripped, status
            FROM site_evidence
            WHERE id = :id
            """
        ),
        {"id": evidence_id},
    ).first()
    if row is None:
        return None
    return dict(row._mapping)


def apply_agent_moderation(
    connection: Connection,
    *,
    evidence_id: UUID,
    faces_or_minors_flagged: bool,
    duplicate_of_existing: bool,
    caption_defamatory: bool,
    decision_override: ModDecision | None = None,
) -> ModerationResult:
    """Always run checklist. Override may only tighten toward reject/hold."""
    row = get_evidence_row(connection, evidence_id)
    if row is None:
        raise SiteEvidenceUploadError("evidence_not_found")
    if row["status"] not in ("submitted", "hold_escalate"):
        raise SiteEvidenceUploadError("evidence_not_modifiable")

    place = get_award_place(connection, UUID(str(row["award_id"])))
    if place is None:
        raise SiteEvidenceUploadError("award_not_found")

    result = run_agent_checklist(
        ModerationInput(
            award_place=place,
            device_hash=str(row["device_hash"]),
            caption=str(row["caption"]) if row["caption"] is not None else None,
            capture_lat=(
                float(str(row["capture_lat"])) if row["capture_lat"] is not None else None
            ),
            capture_lng=(
                float(str(row["capture_lng"])) if row["capture_lng"] is not None else None
            ),
            exif_stripped=bool(row["exif_stripped"]),
            faces_or_minors_flagged=faces_or_minors_flagged,
            duplicate_of_existing=duplicate_of_existing,
            caption_defamatory=caption_defamatory,
        )
    )

    # Never publish past faces. Override may only escalate severity, never publish.
    if faces_or_minors_flagged and result.decision != "reject":
        result = ModerationResult("reject", (*result.reasons, "faces_or_minors"))
    if decision_override in ("reject", "hold_escalate"):
        rank = {"recommend_publish": 0, "hold_escalate": 1, "reject": 2}
        if rank[decision_override] > rank[result.decision]:
            result = ModerationResult(
                decision_override,
                (*result.reasons, f"override_{decision_override}"),
            )
    elif decision_override == "recommend_publish":
        # Ignored when checklist did not already recommend publish.
        if result.decision != "recommend_publish":
            result = ModerationResult(
                result.decision,
                (*result.reasons, "override_publish_ignored"),
            )

    status_map: dict[ModDecision, EvidenceStatus] = {
        "reject": "rejected",
        "hold_escalate": "hold_escalate",
        "recommend_publish": "published_sighting",
    }
    new_status = status_map[result.decision]
    connection.execute(
        text(
            """
            UPDATE site_evidence
            SET status = :status,
                mod_reason = :reason,
                moderated_at = now(),
                updated_at = now()
            WHERE id = :id
            """
        ),
        {
            "id": evidence_id,
            "status": new_status,
            "reason": ",".join(result.reasons),
        },
    )
    return result


def seed_fixture_sightings(
    connection: Connection,
    *,
    award_id: UUID,
    archive: ArchiveFn | None = None,
) -> list[UUID]:
    """Synthetic published sightings for eng demo (#278).

    Requires an existing place pin. Never invents coordinates or addresses.
    Idempotent per device_hash for this award.
    """
    place = get_award_place(connection, award_id)
    if place is None:
        raise SiteEvidenceUploadError("award_not_found")
    if not place.has_pin:
        raise SiteEvidenceUploadError("award_missing_place_pin")
    assert place.lat is not None and place.lng is not None

    def _tiny_png(color: tuple[int, int, int]) -> bytes:
        buf = BytesIO()
        Image.new("RGB", (1, 1), color).save(buf, format="PNG")
        return buf.getvalue()

    def _fake_archive(data: bytes, content_type: str) -> ArchiveStoreResult:
        _ = content_type
        digest = content_hash(data)
        return {
            "archive_key": f"sha256/{digest}",
            "content_hash": digest,
            "byte_count": len(data),
            "created": True,
        }

    store = archive or _fake_archive
    colors = ((220, 60, 60), (60, 180, 80), (60, 100, 220))
    ids: list[UUID] = []
    for i, color in enumerate(colors):
        device = (f"fixture{i}" + ("0" * DEVICE_HASH_MIN_LEN))[:DEVICE_HASH_MIN_LEN]
        existing = connection.execute(
            text(
                """
                SELECT id FROM site_evidence
                WHERE award_id = :award_id
                  AND device_hash = :device_hash
                  AND status = 'published_sighting'
                LIMIT 1
                """
            ),
            {"award_id": award_id, "device_hash": device},
        ).first()
        if existing is not None:
            ids.append(existing.id)
            continue
        submitted = submit_site_evidence(
            connection,
            award_id=award_id,
            photo_bytes=_tiny_png(color),
            content_type="image/png",
            device_hash=device,
            caption=f"Fixture sighting {i + 1}",
            capture_lat=place.lat,
            capture_lng=place.lng,
            archive=store,
        )
        result = apply_agent_moderation(
            connection,
            evidence_id=submitted.id,
            faces_or_minors_flagged=False,
            duplicate_of_existing=False,
            caption_defamatory=False,
        )
        if result.decision != "recommend_publish":
            raise SiteEvidenceUploadError(
                f"fixture_checklist_{result.decision}:{','.join(result.reasons)}"
            )
        ids.append(submitted.id)
    return ids
