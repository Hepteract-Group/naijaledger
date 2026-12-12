"""Site-evidence helpers: place distance, agent checklist, K=3 soft sightings."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, TypedDict, cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

PlaceConfidence = Literal["manual", "geocoded", "unknown"]
EvidenceStatus = Literal["submitted", "rejected", "hold_escalate", "published_sighting"]
ModDecision = Literal["reject", "hold_escalate", "recommend_publish"]

# Default pin radius (metres) — specs/0054.
DEFAULT_PLACE_RADIUS_M = 300.0
CORROBORATION_K = 3
DEVICE_HASH_MIN_LEN = 32


class SightingsPublicFields(TypedDict):
    community_sightings_devices: int
    corroborated_sightings: bool
    community_sightings_label: str
    k: int


def haversine_metres(
    lat1: float,
    lng1: float,
    lat2: float,
    lng2: float,
) -> float:
    """Great-circle distance in metres between two WGS84 points."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _as_float(value: float | Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value)


def _is_finite_wgs84(lat: float, lng: float) -> bool:
    return (
        math.isfinite(lat)
        and math.isfinite(lng)
        and -90.0 <= lat <= 90.0
        and -180.0 <= lng <= 180.0
    )


@dataclass(frozen=True)
class AwardPlace:
    lat: float | None
    lng: float | None
    address: str | None
    confidence: PlaceConfidence

    @property
    def has_pin(self) -> bool:
        return self.lat is not None and self.lng is not None


@dataclass(frozen=True)
class ModerationInput:
    award_place: AwardPlace
    device_hash: str
    caption: str | None
    capture_lat: float | None
    capture_lng: float | None
    exif_stripped: bool
    faces_or_minors_flagged: bool
    duplicate_of_existing: bool
    caption_defamatory: bool
    radius_m: float = DEFAULT_PLACE_RADIUS_M


@dataclass(frozen=True)
class ModerationResult:
    decision: ModDecision
    reasons: tuple[str, ...]


def sightings_public_fields(device_count: int) -> SightingsPublicFields:
    """Public soft-sightings fields from a distinct published-device count."""
    n = max(0, int(device_count))
    return {
        "community_sightings_devices": n,
        "corroborated_sightings": n >= CORROBORATION_K,
        "community_sightings_label": (
            f"{n} community sightings" if n > 0 else "No community sightings yet"
        ),
        "k": CORROBORATION_K,
    }


def run_agent_checklist(inp: ModerationInput) -> ModerationResult:
    """Strict agent checklist. Does not invent completion status.

    Accumulates reason codes; reject beats hold beats recommend_publish.
    """
    reasons: list[str] = []
    reject = False
    hold = False

    if not inp.device_hash.strip() or len(inp.device_hash.strip()) < DEVICE_HASH_MIN_LEN:
        reasons.append("missing_device_hash")
        reject = True

    if inp.faces_or_minors_flagged:
        reasons.append("faces_or_minors")
        reject = True

    if inp.duplicate_of_existing:
        reasons.append("duplicate")
        reject = True

    if inp.caption_defamatory:
        reasons.append("caption_defamatory")
        hold = True

    if not inp.award_place.has_pin:
        reasons.append("no_place_pin")
        hold = True
    else:
        assert inp.award_place.lat is not None and inp.award_place.lng is not None
        if not _is_finite_wgs84(inp.award_place.lat, inp.award_place.lng):
            reasons.append("invalid_place_coords")
            hold = True
        elif inp.capture_lat is None or inp.capture_lng is None:
            reasons.append("gps_missing")
            hold = True
        elif not _is_finite_wgs84(inp.capture_lat, inp.capture_lng):
            reasons.append("invalid_capture_coords")
            reject = True
        else:
            distance = haversine_metres(
                inp.award_place.lat,
                inp.award_place.lng,
                inp.capture_lat,
                inp.capture_lng,
            )
            if distance > inp.radius_m:
                reasons.append("gps_outside_radius")
                reasons.append(f"gps_distance_{int(distance)}m")
                reject = True

    if inp.exif_stripped:
        reasons.append("exif_stripped_note")

    if reject:
        return ModerationResult("reject", tuple(reasons))
    if hold:
        return ModerationResult("hold_escalate", tuple(reasons))
    return ModerationResult("recommend_publish", tuple(reasons) or ("ok",))


def set_award_place(
    connection: Connection,
    *,
    award_id: UUID,
    lat: float | None,
    lng: float | None,
    address: str | None,
    confidence: PlaceConfidence,
) -> None:
    """Manual/ops pin. Never invent — caller supplies values or nulls."""
    if (lat is None) ^ (lng is None):
        raise ValueError("place lat and lng must both be set or both null")
    if lat is None and lng is None:
        if confidence != "unknown":
            raise ValueError("blank pin requires place_confidence='unknown'")
    else:
        assert lat is not None and lng is not None
        if not _is_finite_wgs84(lat, lng):
            raise ValueError("place lat/lng must be finite WGS84 coordinates")

    connection.execute(
        text(
            """
            UPDATE awards
            SET place_lat = :lat,
                place_lng = :lng,
                place_address = :address,
                place_confidence = :confidence,
                updated_at = now()
            WHERE id = :award_id
            """
        ),
        {
            "award_id": award_id,
            "lat": lat,
            "lng": lng,
            "address": address,
            "confidence": confidence,
        },
    )


def get_award_place(connection: Connection, award_id: UUID) -> AwardPlace | None:
    row = connection.execute(
        text(
            """
            SELECT place_lat, place_lng, place_address, place_confidence
            FROM awards WHERE id = :id
            """
        ),
        {"id": award_id},
    ).first()
    if row is None:
        return None
    raw_confidence = row.place_confidence
    confidence: PlaceConfidence = (
        cast(PlaceConfidence, raw_confidence)
        if raw_confidence in ("manual", "geocoded", "unknown")
        else "unknown"
    )
    return AwardPlace(
        lat=_as_float(row.place_lat),
        lng=_as_float(row.place_lng),
        address=row.place_address,
        confidence=confidence,
    )


def count_distinct_published_devices(connection: Connection, award_id: UUID) -> int:
    value = connection.execute(
        text(
            """
            SELECT COUNT(DISTINCT device_hash)
            FROM site_evidence
            WHERE award_id = :award_id
              AND status = 'published_sighting'
            """
        ),
        {"award_id": award_id},
    ).scalar_one()
    return int(value or 0)


def soft_sightings_badge(connection: Connection, award_id: UUID) -> dict[str, int | bool | str]:
    """Public soft badge — never claims completion."""
    n = count_distinct_published_devices(connection, award_id)
    fields = sightings_public_fields(n)
    return {
        "community_sightings_devices": fields["community_sightings_devices"],
        "corroborated_sightings": fields["corroborated_sightings"],
        "label": fields["community_sightings_label"],
        "k": fields["k"],
    }
