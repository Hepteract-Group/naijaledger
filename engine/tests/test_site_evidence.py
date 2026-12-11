"""Unit tests for site-evidence distance, agent checklist, K=3 badge helpers."""

from __future__ import annotations

from naijaledger.finance.site_evidence import (
    CORROBORATION_K,
    AwardPlace,
    ModerationInput,
    haversine_metres,
    run_agent_checklist,
)


def test_haversine_zero_for_same_point() -> None:
    assert haversine_metres(7.621, 5.221, 7.621, 5.221) == 0.0


def test_haversine_nearby_ado_ekiti_scale() -> None:
    # ~111 m per 0.001 deg latitude
    d = haversine_metres(7.6210, 5.2210, 7.6220, 5.2210)
    assert 100.0 < d < 130.0


def test_checklist_rejects_minors() -> None:
    result = run_agent_checklist(
        ModerationInput(
            award_place=AwardPlace(7.62, 5.22, "School Rd", "manual"),
            device_hash="dev-a",
            caption=None,
            capture_lat=7.62,
            capture_lng=5.22,
            exif_stripped=False,
            faces_or_minors_flagged=True,
            duplicate_of_existing=False,
            caption_defamatory=False,
        )
    )
    assert result.decision == "reject"
    assert "faces_or_minors" in result.reasons


def test_checklist_holds_without_pin() -> None:
    result = run_agent_checklist(
        ModerationInput(
            award_place=AwardPlace(None, None, None, "unknown"),
            device_hash="dev-a",
            caption=None,
            capture_lat=7.62,
            capture_lng=5.22,
            exif_stripped=False,
            faces_or_minors_flagged=False,
            duplicate_of_existing=False,
            caption_defamatory=False,
        )
    )
    assert result.decision == "hold_escalate"
    assert "no_place_pin" in result.reasons


def test_checklist_recommends_publish_near_pin() -> None:
    result = run_agent_checklist(
        ModerationInput(
            award_place=AwardPlace(7.621, 5.221, "Ado-Ekiti", "manual"),
            device_hash="dev-b",
            caption="Fence from road",
            capture_lat=7.6211,
            capture_lng=5.2211,
            exif_stripped=False,
            faces_or_minors_flagged=False,
            duplicate_of_existing=False,
            caption_defamatory=False,
        )
    )
    assert result.decision == "recommend_publish"


def test_checklist_escalates_defamatory_caption() -> None:
    result = run_agent_checklist(
        ModerationInput(
            award_place=AwardPlace(7.62, 5.22, "x", "manual"),
            device_hash="dev-c",
            caption="Contractor stole the money",
            capture_lat=7.62,
            capture_lng=5.22,
            exif_stripped=False,
            faces_or_minors_flagged=False,
            duplicate_of_existing=False,
            caption_defamatory=True,
        )
    )
    assert result.decision == "hold_escalate"
    assert "caption_defamatory" in result.reasons


def test_corroboration_k_is_three() -> None:
    assert CORROBORATION_K == 3
