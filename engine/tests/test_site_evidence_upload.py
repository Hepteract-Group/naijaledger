"""Unit tests for site-evidence upload helpers (spec 0054)."""

from __future__ import annotations

from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from naijaledger.archive.storage import content_hash
from naijaledger.finance.site_evidence_upload import (
    SiteEvidenceUploadError,
    submit_site_evidence,
    validate_photo,
)


def _png(color: tuple[int, int, int] = (10, 20, 30)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (2, 2), color).save(buf, format="PNG")
    return buf.getvalue()


def test_validate_photo_accepts_png() -> None:
    assert validate_photo(_png(), "image/png") == "image/png"


def test_validate_photo_rejects_wrong_type() -> None:
    with pytest.raises(SiteEvidenceUploadError, match="unsupported_content_type"):
        validate_photo(_png(), "application/pdf")


def test_validate_photo_rejects_garbage() -> None:
    with pytest.raises(SiteEvidenceUploadError, match="invalid_image"):
        validate_photo(b"not-an-image", "image/png")


def test_submit_requires_device_hash_length() -> None:
    with pytest.raises(SiteEvidenceUploadError, match="invalid_device_hash"):
        submit_site_evidence(
            connection=None,  # type: ignore[arg-type]
            award_id=uuid4(),
            photo_bytes=_png(),
            content_type="image/png",
            device_hash="short",
            archive=lambda data, _content_type: {
                "archive_key": f"sha256/{content_hash(data)}",
                "content_hash": content_hash(data),
                "byte_count": len(data),
                "created": True,
            },
        )


def test_strip_exif_reencode_produces_bytes() -> None:
    from naijaledger.finance.site_evidence_upload import strip_exif_reencode

    cleaned = strip_exif_reencode(_png(), "image/png")
    assert cleaned.startswith(b"\x89PNG")
    assert validate_photo(cleaned, "image/png") == "image/png"


def test_seed_fixture_requires_existing_pin() -> None:
    from naijaledger.finance.site_evidence import AwardPlace
    from naijaledger.finance.site_evidence_upload import seed_fixture_sightings

    class _Conn:
        def execute(self, *_args: object, **_kwargs: object) -> object:
            raise AssertionError("should not insert without pin")

    # Monkeypatch get_award_place via module attribute
    import naijaledger.finance.site_evidence_upload as mod

    original = mod.get_award_place
    mod.get_award_place = lambda _c, _id: AwardPlace(None, None, None, "unknown")  # type: ignore[assignment]
    try:
        with pytest.raises(SiteEvidenceUploadError, match="award_missing_place_pin"):
            seed_fixture_sightings(_Conn(), award_id=uuid4())  # type: ignore[arg-type]
    finally:
        mod.get_award_place = original
