"""Unit tests for site-evidence distance, agent checklist, K=3 badge helpers."""

from __future__ import annotations

from uuid import uuid4

import pytest

from naijaledger.finance.site_evidence import (
    CORROBORATION_K,
    DEVICE_HASH_MIN_LEN,
    AwardPlace,
    ModerationInput,
    haversine_metres,
    run_agent_checklist,
    set_award_place,
    sightings_public_fields,
)

_HASH_A = "a" * DEVICE_HASH_MIN_LEN
_HASH_B = "b" * DEVICE_HASH_MIN_LEN
_HASH_C = "c" * DEVICE_HASH_MIN_LEN


def _base_input(**overrides: object) -> ModerationInput:
    values: dict[str, object] = {
        "award_place": AwardPlace(7.621, 5.221, "Ado-Ekiti", "manual"),
        "device_hash": _HASH_A,
        "caption": None,
        "capture_lat": 7.621,
        "capture_lng": 5.221,
        "exif_stripped": False,
        "faces_or_minors_flagged": False,
        "duplicate_of_existing": False,
        "caption_defamatory": False,
    }
    values.update(overrides)
    return ModerationInput(**values)  # type: ignore[arg-type]


def test_haversine_zero_for_same_point() -> None:
    assert haversine_metres(7.621, 5.221, 7.621, 5.221) == 0.0


def test_haversine_nearby_ado_ekiti_scale() -> None:
    # ~111 m per 0.001 deg latitude
    d = haversine_metres(7.6210, 5.2210, 7.6220, 5.2210)
    assert 100.0 < d < 130.0


def test_checklist_rejects_minors() -> None:
    result = run_agent_checklist(_base_input(faces_or_minors_flagged=True))
    assert result.decision == "reject"
    assert "faces_or_minors" in result.reasons


def test_checklist_rejects_blank_device_hash() -> None:
    result = run_agent_checklist(_base_input(device_hash=""))
    assert result.decision == "reject"
    assert "missing_device_hash" in result.reasons


def test_checklist_rejects_short_device_hash() -> None:
    result = run_agent_checklist(_base_input(device_hash="short"))
    assert result.decision == "reject"
    assert "missing_device_hash" in result.reasons


def test_checklist_rejects_duplicate() -> None:
    result = run_agent_checklist(_base_input(duplicate_of_existing=True))
    assert result.decision == "reject"
    assert "duplicate" in result.reasons


def test_checklist_holds_without_pin() -> None:
    result = run_agent_checklist(_base_input(award_place=AwardPlace(None, None, None, "unknown")))
    assert result.decision == "hold_escalate"
    assert "no_place_pin" in result.reasons


def test_checklist_holds_missing_gps() -> None:
    result = run_agent_checklist(_base_input(capture_lat=None, capture_lng=None))
    assert result.decision == "hold_escalate"
    assert "gps_missing" in result.reasons


def test_checklist_rejects_outside_radius_stable_code() -> None:
    # ~1.1 km north of pin — outside default 300 m
    result = run_agent_checklist(_base_input(capture_lat=7.631, capture_lng=5.221))
    assert result.decision == "reject"
    assert "gps_outside_radius" in result.reasons
    assert any(r.startswith("gps_distance_") for r in result.reasons)


def test_checklist_boundary_inside_300m() -> None:
    # ~111 m north — inside 300 m
    result = run_agent_checklist(_base_input(capture_lat=7.622, capture_lng=5.221))
    assert result.decision == "recommend_publish"


def test_checklist_rejects_non_finite_capture() -> None:
    result = run_agent_checklist(_base_input(capture_lat=float("inf"), capture_lng=5.221))
    assert result.decision == "reject"
    assert "invalid_capture_coords" in result.reasons


def test_checklist_accumulates_defamation_and_outside_radius() -> None:
    result = run_agent_checklist(
        _base_input(
            caption_defamatory=True,
            capture_lat=7.631,
            capture_lng=5.221,
        )
    )
    assert result.decision == "reject"
    assert "caption_defamatory" in result.reasons
    assert "gps_outside_radius" in result.reasons


def test_checklist_recommends_publish_near_pin() -> None:
    result = run_agent_checklist(
        _base_input(
            device_hash=_HASH_B,
            caption="Fence from road",
            capture_lat=7.6211,
            capture_lng=5.2211,
        )
    )
    assert result.decision == "recommend_publish"


def test_checklist_escalates_defamatory_caption() -> None:
    result = run_agent_checklist(
        _base_input(
            device_hash=_HASH_C,
            caption="Contractor stole the money",
            caption_defamatory=True,
        )
    )
    assert result.decision == "hold_escalate"
    assert "caption_defamatory" in result.reasons


def test_sightings_badge_k_threshold() -> None:
    assert CORROBORATION_K == 3
    two = sightings_public_fields(2)
    assert two["corroborated_sightings"] is False
    assert two["community_sightings_devices"] == 2
    assert two["community_sightings_label"] == "2 community sightings"
    three = sightings_public_fields(3)
    assert three["corroborated_sightings"] is True
    assert three["k"] == CORROBORATION_K
    zero = sightings_public_fields(0)
    assert zero["community_sightings_label"] == "No community sightings yet"


def test_set_award_place_rejects_one_sided_pin() -> None:
    with pytest.raises(ValueError, match="both be set"):
        set_award_place(
            connection=None,  # type: ignore[arg-type]
            award_id=uuid4(),
            lat=7.62,
            lng=None,
            address=None,
            confidence="manual",
        )
