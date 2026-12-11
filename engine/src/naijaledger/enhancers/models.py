"""Enhancer document models (spec 0051)."""

from datetime import datetime
from typing import Any, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

EnhancerTextPolicy = Literal["excerpt", "paraphrase", "metadata_only"]
EnhancerCategory = Literal["budget", "loan", "procurement", "oversight"]
EnhancerChamber = Literal["senate", "house"]

EXCERPT_MAX_CHARS = 400


class EnhancerDocument(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_id: UUID
    fetch_record_id: UUID
    document_id: UUID
    outbound_url: str
    title: str
    published_at: datetime | None = None
    authors: list[str] | None = None
    lede: str | None = None
    excerpt: str | None = None
    summary: str | None = None
    text_policy: EnhancerTextPolicy
    category: EnhancerCategory
    chamber: EnhancerChamber | None = None
    event_fingerprint: str | None = None
    also_reported_by: list[UUID] | None = None
    summary_model: str | None = None
    summary_model_version: str | None = None
    raw_extract: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class EnhancerCreate(BaseModel):
    source_id: UUID
    fetch_record_id: UUID
    document_id: UUID
    outbound_url: str = Field(min_length=1)
    title: str = Field(min_length=1)
    published_at: datetime | None = None
    authors: list[str] | None = None
    lede: str | None = None
    excerpt: str | None = None
    summary: str | None = None
    text_policy: EnhancerTextPolicy
    category: EnhancerCategory
    chamber: EnhancerChamber | None = None
    summary_model: str | None = None
    summary_model_version: str | None = None
    raw_extract: dict[str, Any] | None = None


class EnhancerIngestResult(TypedDict):
    enhancer_id: UUID | None
    fetch_record_id: UUID | None
    document_id: UUID | None
    ok: bool
    error: str | None
