"""Public response DTOs for the read API (spec 0023)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

# Money convention (specs 0011/0012): API exposes integer minor units; UI divides by 100.
ValueAmountKobo = Annotated[
    int | None,
    Field(
        description=(
            "Integer minor units (kobo for NGN). Clients must divide by 100 for major-unit display."
        ),
    ),
]


class Page(BaseModel, Generic[T]):
    items: list[T]
    limit: int
    offset: int
    count: int = Field(description="Length of this page (len(items)).")
    total: int = Field(
        description=(
            "Filtered archive total matching the same filters as this page. "
            "Used for numbered pagination. Not invented."
        ),
    )


class PaymentFilterParty(BaseModel):
    id: UUID
    name: str


class PaymentFilterOptions(BaseModel):
    """Distinct paying orgs, recipients, and source_ref prefixes from stored payments."""

    agencies: list[PaymentFilterParty]
    beneficiaries: list[PaymentFilterParty]
    source_prefixes: list[str]


class PublicSource(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    url: str
    jurisdiction: str
    region: str | None
    category: str
    format: str
    fetch_method: str
    status: str
    ingest_role: str
    health_status: str
    expected_cadence: float | None = Field(
        description="Cadence in seconds, or null when unset",
    )
    created_at: datetime
    updated_at: datetime


class PublicParty(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    party_type: str
    canonical_name: str
    aliases: list[str]
    roles: list[str] = Field(
        default_factory=list,
        description=(
            "OCDS roles from parties.meta.roles (e.g. buyer, procuringentity, supplier). "
            "Empty when unknown. Not PII — identifiers/address remain withheld (#232)."
        ),
    )
    merged_into_id: UUID | None
    portal_class: str | None = Field(
        default=None,
        description="Portal-declared contractor class / organisation type. Not CAC.",
    )
    portal_asset_range: str | None = Field(
        default=None,
        description="Portal-declared asset range for the contractor. Not CAC.",
    )
    portal_employee_count: str | None = Field(
        default=None,
        description="Portal-declared employee count string. Not CAC / not invented.",
    )
    created_at: datetime
    updated_at: datetime


class PublicTender(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ocid: str | None
    agency_id: UUID
    title: str
    method: str | None
    value_amount: ValueAmountKobo = None
    currency: str
    bidding_opens_at: datetime | None
    bidding_closes_at: datetime | None
    state_code: str | None = None
    lga: str | None = None
    fiscal_year: int | None = None
    ocp_retrieved_on: str | None = None
    portal_status: str | None = Field(
        default=None,
        description=(
            "Portal-declared procurement listing status (human-readable when known). "
            "Not OCDS contract.status."
        ),
    )
    publication_date: str | None = Field(
        default=None,
        description="Portal publication date (ISO YYYY-MM-DD) when present on the source table.",
    )
    portal_class: str | None = Field(
        default=None,
        description=(
            "Portal-declared contractor class / organisation type. Not CAC registry data."
        ),
    )
    created_at: datetime
    updated_at: datetime


class PublicFacets(BaseModel):
    """Distinct facet values for Explore drill-down (spec 0034)."""

    states: list[dict[str, str]]
    years: list[int]
    lgas: list[str]


class PublicMapState(BaseModel):
    """Per-state map aggregates (spec 0035). contract_volume is tender value sum in kobo."""

    id: str
    name: str
    lat: float
    lng: float
    contract_volume: int
    tender_count: int
    open_flag_count: int
    anomaly_density: float
    ocp_archive_tender_count: int = 0
    ocp_retrieved_on_min: str | None = None
    ocp_retrieved_on_max: str | None = None


class PublicGraphNode(BaseModel):
    """Live graph node. Additive finance fields are null/omitted when unknown."""

    id: str
    labels: list[str]
    name: str
    kind: Literal["party", "tender", "award", "contract"]
    ocid: str | None = None
    value_amount: ValueAmountKobo = None
    currency: str | None = None
    awarded_at: str | None = None
    state_code: str | None = None
    state_name: str | None = None
    lga: str | None = None
    fiscal_year: int | None = None


class PublicGraphLink(BaseModel):
    id: str
    source: str
    target: str
    rel_type: str


class PublicGraphMatch(BaseModel):
    id: str
    kind: Literal["party", "tender", "award", "contract"]
    name: str


class PublicGraphFiltersApplied(BaseModel):
    kind: list[str] | None = None
    state: str | None = None
    q: str | None = None
    seed_id: str | None = None


class PublicGraphDocument(BaseModel):
    """Live Memgraph subgraph (specs 0036, 0061). available=false when Bolt unreachable."""

    id: str
    title: str
    demo: bool = False
    available: bool = True
    nodes: list[PublicGraphNode]
    links: list[PublicGraphLink]
    matches: list[PublicGraphMatch] | None = None
    search_unavailable: bool | None = None
    filters_applied: PublicGraphFiltersApplied | None = None


class PublicAward(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tender_id: UUID
    supplier_id: UUID
    value_amount: ValueAmountKobo = None
    currency: str
    awarded_at: datetime | None
    ocp_retrieved_on: str | None = None
    place_lat: float | None = None
    place_lng: float | None = None
    place_address: str | None = None
    place_confidence: str = "unknown"
    community_sightings_devices: int = 0
    corroborated_sightings: bool = False
    community_sightings_label: str = "No community sightings yet"
    created_at: datetime
    updated_at: datetime


class PublicContract(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    award_id: UUID | None
    supplier_id: UUID
    agency_id: UUID
    value_amount: ValueAmountKobo = None
    currency: str
    signed_at: datetime | None
    status: str | None
    ocp_retrieved_on: str | None = None
    created_at: datetime
    updated_at: datetime


class PublicBudgetLine(BaseModel):
    """Public appropriation line (spec 0057). Amounts are integer kobo."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    fiscal_year: int
    agency_id: UUID
    agency_name: str | None = None
    code: str
    description: str | None = None
    allocated_amount: ValueAmountKobo = None
    revised_amount: ValueAmountKobo = None
    released_amount: ValueAmountKobo = None
    utilised_amount: ValueAmountKobo = None
    currency: str
    jurisdiction: str
    region: str | None = None
    source_id: UUID | None = None
    source_name: str | None = None
    row_class: Literal["leaf", "parent", "total", "unclassified"] | None = None
    created_at: datetime
    updated_at: datetime


class PublicPayment(BaseModel):
    """Public payment row (journey embeds + `/v1/payments` list).

    Omits ``meta``. ``source_ref`` is optional so tender-journey embeds that
    never selected it stay valid; list/detail routes include it when present
    (e.g. ``govspend:{payment_no}``).
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contract_id: UUID | None
    agency_id: UUID
    beneficiary_id: UUID | None
    amount: Annotated[
        int,
        Field(
            description=(
                "Integer minor units (kobo for NGN). "
                "Clients must divide by 100 for major-unit display."
            ),
        ),
    ]
    currency: str
    paid_at: datetime | None
    purpose: str | None
    source_ref: str | None = Field(
        default=None,
        description="Stable upsert key when known (e.g. govspend:{payment_no}).",
    )
    created_at: datetime
    updated_at: datetime


class PublicPartySummary(BaseModel):
    """Minimal party identity for journey embeds (spec 0023 PII: no identifiers/address)."""

    id: UUID
    canonical_name: str
    party_type: str
    roles: list[str] = Field(
        default_factory=list,
        description="OCDS roles from meta.roles; empty when unknown (#263).",
    )


class PublicJourneyAward(BaseModel):
    """Award step on a tender journey, with supplier name resolved."""

    id: UUID
    awarded_at: datetime | None
    value_amount: ValueAmountKobo = None
    currency: str
    place_lat: float | None = None
    place_lng: float | None = None
    place_address: str | None = None
    place_confidence: str = "unknown"
    supplier: PublicPartySummary


class PublicJourneyDocument(BaseModel):
    """Document stub linked via provenance_edges (no archive bytes / no signed URL)."""

    id: UUID
    sha256: str
    format: str
    source_id: UUID
    source_name: str
    title: str | None = None
    archive_available: bool
    source_url: str | None = Field(
        default=None,
        description=(
            "Public fetch or catalog URL for this document when known "
            "(fetch_records.url, else sources.url). Display only — not fetched server-side (#264)."
        ),
    )
    fetched_at: datetime | None = Field(
        default=None,
        description="When the linked fetch_record was requested, if known (#264).",
    )


class PublicProvenanceEdgeStub(BaseModel):
    """Edge fields the FE provenance strip needs (no page/region bbox in v1)."""

    id: UUID
    document_id: UUID
    extraction_id: UUID
    method: str
    derivation: str
    confidence: float


class PublicBudgetLineProvenanceEdge(PublicProvenanceEdgeStub):
    """Budget-line provenance edge. Page is the archived PDF page when stored."""

    page: int | None = None


class PublicBudgetLineProvenance(BaseModel):
    """Subject provenance for one budget line. Never invents edges."""

    subject_type: str
    subject_id: UUID
    edge_count: int
    status: Literal["present", "missing"]
    documents: list[PublicJourneyDocument]
    edges: list[PublicBudgetLineProvenanceEdge]


class PublicJourneyProvenance(BaseModel):
    """Provenance for journey embeds and subject `/provenance` routes (#229)."""

    edge_count: int
    status: Literal["present", "missing"]
    documents: list[PublicJourneyDocument]
    edges: list[PublicProvenanceEdgeStub]


class PublicSubjectProvenance(PublicJourneyProvenance):
    """Subject-scoped provenance (tender / award / party / payment). Never invents edges."""

    subject_type: str
    subject_id: UUID


class PublicTenderJourney(BaseModel):
    """Allocation-journey aggregate for one tender (issue #227 / DD2)."""

    tender: PublicTender
    agency: PublicPartySummary
    awards: list[PublicJourneyAward]
    contracts: list[PublicContract]
    payments: list[PublicPayment]
    provenance: PublicJourneyProvenance


class PublicFlag(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    subject_type: str
    subject_id: UUID
    rule: str
    severity: str
    evidence: dict[str, Any]
    status: str
    created_at: datetime
    updated_at: datetime


class PublicStoryCitation(BaseModel):
    id: str
    label: str
    href: str | None = None


class PublicStoryVisual(BaseModel):
    kind: Literal["stat", "quote", "placeholder"]
    title: str
    value: str | None = None
    detail: str | None = None


class PublicStoryStep(BaseModel):
    id: str
    headline: str
    body: str
    visual: PublicStoryVisual
    citations: list[PublicStoryCitation]


class PublicStoryNext(BaseModel):
    label: str
    to: str


class PublicStory(BaseModel):
    """Published scrollytelling narrative (spec 0038 / 0051). Always demo=false."""

    id: UUID
    slug: str
    title: str
    lede: str
    demo: Literal[False] = False
    steps: list[PublicStoryStep]
    next: PublicStoryNext
    published_at: datetime
    category: Literal["budget", "loan", "procurement", "oversight"] | None = None


class AnalyticsHonesty(BaseModel):
    metric: str
    caption: str
    unavailable_reason: str | None = None


class AnalyticsOverview(BaseModel):
    """National Analytics overview aggregates (spec 0063)."""

    money_in_kobo: int | None = None
    federal_allocated_sum_kobo: int | None = None
    federal_allocated_blank_count: int
    federal_total_like_description_count: int
    tender_totals_kobo: int | None = None
    tender_count: int
    tender_blank_amount_count: int
    payments_recorded_kobo: int | None = None
    payments_recorded_unavailable_reason: str | None = None
    award_count: int | None = None
    award_blank_year_count: int
    award_blank_state_count: int
    signed_deal_count: int | None = None
    signed_deal_unavailable_reason: str | None = None
    signed_deal_blank_year_count: int
    signed_deal_blank_state_count: int
    tender_blank_year_count: int
    payments_blank_year_count: int
    federal_allocated_blank_year_count: int
    source_families: list[str]
    compare: Literal["none", "previous_year", "another_state"]
    compare_overview: AnalyticsOverview | None = None
    honesty: list[AnalyticsHonesty]


AnalyticsOverview.model_rebuild()


class AnalyticsSeriesPoint(BaseModel):
    key: str
    label: str
    value: int | None
    n: int


class AnalyticsSeries(BaseModel):
    metric: Literal["tender_totals", "payments_recorded", "federal_allocated", "award_count"]
    group_by: Literal["state", "year", "agency", "supplier", "paid_month"]
    points: list[AnalyticsSeriesPoint]
    n: int
    blank_count: int
    truncated: bool
    caption: str
    unavailable_reason: str | None = None
