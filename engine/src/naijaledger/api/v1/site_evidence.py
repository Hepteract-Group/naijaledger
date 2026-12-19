"""Site-evidence upload, published list, and agent moderation (spec 0054)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.api.auth_partner import PartnerAuth
from naijaledger.api.deps import get_connection
from naijaledger.finance.site_evidence import ModDecision
from naijaledger.finance.site_evidence_upload import (
    ALLOWED_PHOTO_TYPES,
    MAX_PHOTO_BYTES,
    SiteEvidenceUploadError,
    apply_agent_moderation,
    list_published_sightings,
    load_published_sighting_photo,
    submit_site_evidence,
)

router = APIRouter(tags=["site-evidence"])


class SubmittedEvidenceResponse(BaseModel):
    id: UUID
    award_id: UUID
    document_id: UUID
    status: Literal["submitted"]
    content_hash: str


class PublicSightingResponse(BaseModel):
    id: UUID
    award_id: UUID
    document_id: UUID
    caption: str | None = None
    capture_lat: float | None = None
    capture_lng: float | None = None
    capture_at: datetime | None = None
    created_at: datetime


class ModerateEvidenceRequest(BaseModel):
    faces_or_minors_flagged: bool = False
    duplicate_of_existing: bool = False
    caption_defamatory: bool = False
    decision_override: ModDecision | None = Field(
        default=None,
        description=(
            "Optional tighten-only override (`reject` / `hold_escalate`). "
            "Checklist always runs; cannot force publish past a fail."
        ),
    )


class ModerateEvidenceResponse(BaseModel):
    evidence_id: UUID
    decision: ModDecision
    reasons: list[str]


def _http_for_upload_error(exc: SiteEvidenceUploadError) -> HTTPException:
    code = str(exc)
    status = {
        "award_not_found": 404,
        "evidence_not_found": 404,
        "evidence_not_modifiable": 409,
    }.get(code, 400)
    return HTTPException(status_code=status, detail=code)


@router.post(
    "/site-evidence",
    response_model=SubmittedEvidenceResponse,
    status_code=201,
    summary="Upload a site-evidence photo (quarantine)",
    description=(
        "Anonymous photo upload against an award. Stored in the archive and "
        "quarantined as `submitted` — never public until agent moderation. "
        "Photos only (jpeg/png/webp). Soft sightings wording only after publish."
    ),
)
async def upload_site_evidence_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    award_id: Annotated[UUID, Form()],
    device_hash: Annotated[str, Form()],
    photo: Annotated[UploadFile, File()],
    caption: Annotated[str | None, Form()] = None,
    capture_lat: Annotated[float | None, Form()] = None,
    capture_lng: Annotated[float | None, Form()] = None,
    capture_at: Annotated[datetime | None, Form()] = None,
) -> SubmittedEvidenceResponse:
    content_type = (photo.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_PHOTO_TYPES:
        raise HTTPException(status_code=400, detail="unsupported_content_type")
    data = await photo.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="photo_too_large")
    try:
        submitted = submit_site_evidence(
            connection,
            award_id=award_id,
            photo_bytes=data,
            content_type=content_type,
            device_hash=device_hash,
            caption=caption,
            capture_lat=capture_lat,
            capture_lng=capture_lng,
            capture_at=capture_at,
        )
    except SiteEvidenceUploadError as exc:
        raise _http_for_upload_error(exc) from exc
    return SubmittedEvidenceResponse(
        id=submitted.id,
        award_id=submitted.award_id,
        document_id=submitted.document_id,
        status="submitted",
        content_hash=submitted.content_hash,
    )


@router.get(
    "/awards/{award_id}/site-evidence",
    response_model=list[PublicSightingResponse],
    summary="Published community sightings for an award",
    description=(
        "Returns only `published_sighting` rows. Soft civic copy — never "
        "'verified complete'. Device hashes are never returned."
    ),
)
def list_award_site_evidence_endpoint(
    award_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> list[PublicSightingResponse]:
    exists = connection.execute(
        text("SELECT 1 FROM awards WHERE id = :id"),
        {"id": award_id},
    ).first()
    if exists is None:
        raise HTTPException(status_code=404, detail="award not found")
    items = list_published_sightings(connection, award_id)
    return [
        PublicSightingResponse(
            id=item.id,
            award_id=item.award_id,
            document_id=item.document_id,
            caption=item.caption,
            capture_lat=item.capture_lat,
            capture_lng=item.capture_lng,
            capture_at=item.capture_at,
            created_at=item.created_at,
        )
        for item in items
    ]


@router.get(
    "/site-evidence/{evidence_id}/photo",
    summary="Published community sighting photo bytes",
    description=(
        "Serves archived photo bytes only when the row is `published_sighting`. "
        "Unknown, unpublished, and missing-archive ids all return 404. "
        "Never returns `device_hash`. There is no public bytes route keyed by document id."
    ),
    responses={
        200: {"content": {"image/jpeg": {}, "image/png": {}, "image/webp": {}}},
        404: {"description": "Not found"},
    },
)
def get_site_evidence_photo_endpoint(
    evidence_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> Response:
    photo = load_published_sighting_photo(connection, evidence_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="not found")
    return Response(content=photo.data, media_type=photo.content_type)


@router.post(
    "/site-evidence/{evidence_id}/moderate",
    response_model=ModerateEvidenceResponse,
    summary="Agent moderation decision (partner token)",
    description=(
        "Runs the agent checklist (or optional override) and updates quarantine "
        "status. `recommend_publish` becomes a soft community sighting only."
    ),
)
def moderate_site_evidence_endpoint(
    evidence_id: UUID,
    body: ModerateEvidenceRequest,
    connection: Annotated[Connection, Depends(get_connection)],
    _token: PartnerAuth,
) -> ModerateEvidenceResponse:
    try:
        result = apply_agent_moderation(
            connection,
            evidence_id=evidence_id,
            faces_or_minors_flagged=body.faces_or_minors_flagged,
            duplicate_of_existing=body.duplicate_of_existing,
            caption_defamatory=body.caption_defamatory,
            decision_override=body.decision_override,
        )
    except SiteEvidenceUploadError as exc:
        raise _http_for_upload_error(exc) from exc
    return ModerateEvidenceResponse(
        evidence_id=evidence_id,
        decision=result.decision,
        reasons=list(result.reasons),
    )
