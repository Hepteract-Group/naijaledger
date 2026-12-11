"""Site-evidence helpers: place distance, agent checklist, K=3 soft sightings."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

PlaceConfidence = Literal["manual", "geocoded", "unknown"]
EvidenceStatus = Literal["submitted", "rejected", "hold_escalate", "published_sighting"]
ModDecision = Literal["reject", "hold_escalate", "recommend_publish"]

# Default pin radius (metres) — specs/0047.
DEFAULT_PLACE_RADIUS_M = 300.0
CORROBORATION_K = 3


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


def run_agent_checklist(inp: ModerationInput) -> ModerationResult:
    """Strict agent checklist. Does not invent completion status."""
    reasons: list[str] = []

    if not inp.device_hash.strip():
        return ModerationResult("reject", ("missing_device_hash",))

    if inp.faces_or_minors_flagged:
        return ModerationResult("reject", ("faces_or_minors",))

    if inp.duplicate_of_existing:
        return ModerationResult("reject", ("duplicate",))

    if inp.caption_defamatory:
        return ModerationResult("hold_escalate", ("caption_defamatory",))

    if not inp.award_place.has_pin:
        return ModerationResult("hold_escalate", ("no_place_pin",))

    assert inp.award_place.lat is not None and inp.award_place.lng is not None
    if inp.capture_lat is None or inp.capture_lng is None:
        reasons.append("gps_missing")
        return ModerationResult("hold_escalate", tuple(reasons))

    distance = haversine_metres(
        inp.award_place.lat,
        inp.award_place.lng,
        inp.capture_lat,
        inp.capture_lng,
    )
    if distance > inp.radius_m:
        return ModerationResult(
            "reject",
            (f"gps_outside_radius_{int(distance)}m",),
        )

    if inp.exif_stripped:
        reasons.append("exif_stripped_note")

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


def soft_sightings_badge(connection: Connection, award_id: UUID) -> dict[str, object]:
    """Public soft badge — never claims completion."""
    n = count_distinct_published_devices(connection, award_id)
    return {
        "community_sightings_devices": n,
        "corroborated_sightings": n >= CORROBORATION_K,
        "label": (
            f"{n} community sightings"
            if n > 0
            else "No community sightings yet"
        ),
        "k": CORROBORATION_K,
    }
