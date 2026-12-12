from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection

from naijaledger.api.deps import get_connection
from naijaledger.api.pagination import DEFAULT_LIMIT, LimitQuery, OffsetQuery
from naijaledger.api.queries import (
    PaymentNotFoundError,
    get_public_payment,
    get_public_subject_provenance,
    list_public_payments,
)
from naijaledger.api.schemas import Page, PublicPayment, PublicSubjectProvenance

router = APIRouter(tags=["payments"])


@router.get(
    "/payments",
    response_model=Page[PublicPayment],
    summary="List public payments",
    description=(
        "Canonical payments including federal GovSpend rows (often null contract_id). "
        "Amounts are integer kobo. Credit BudgIT GovSpend when source_ref starts with "
        "govspend:. No meta blob on the wire."
    ),
)
def list_payments_endpoint(
    connection: Annotated[Connection, Depends(get_connection)],
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
    agency_id: Annotated[
        UUID | None,
        Query(description="Filter by paying agency party id"),
    ] = None,
    beneficiary_id: Annotated[
        UUID | None,
        Query(description="Filter by beneficiary party id"),
    ] = None,
    q: Annotated[
        str | None,
        Query(description="ILIKE filter on purpose"),
    ] = None,
    source_ref_prefix: Annotated[
        str | None,
        Query(
            description="Prefix match on source_ref (e.g. govspend:)",
            max_length=64,
        ),
    ] = None,
) -> Page[PublicPayment]:
    items = list_public_payments(
        connection,
        limit=limit,
        offset=offset,
        agency_id=agency_id,
        beneficiary_id=beneficiary_id,
        q=q,
        source_ref_prefix=source_ref_prefix,
    )
    return Page(items=items, limit=limit, offset=offset, count=len(items))


@router.get(
    "/payments/{payment_id}/provenance",
    response_model=PublicSubjectProvenance,
    summary="Provenance edges for one payment",
    description=(
        "Live document/extraction citation for a payment. "
        "Zero edges return status=missing (never invent). "
        "No public archive byte download or signed URL in this route."
    ),
)
def get_payment_provenance_endpoint(
    payment_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicSubjectProvenance:
    try:
        return get_public_subject_provenance(
            connection,
            subject_type="payment",
            subject_id=payment_id,
        )
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=404, detail="payment not found") from exc


@router.get("/payments/{payment_id}", response_model=PublicPayment)
def get_payment_endpoint(
    payment_id: UUID,
    connection: Annotated[Connection, Depends(get_connection)],
) -> PublicPayment:
    try:
        return get_public_payment(connection, payment_id)
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=404, detail="payment not found") from exc
