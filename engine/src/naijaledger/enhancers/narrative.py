"""Build enhancer narrative drafts and enqueue for human review (spec 0051)."""

from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.enhancers.models import EnhancerDocument
from naijaledger.enhancers.service import EnhancerValidationError, get_enhancer_document
from naijaledger.review.models import ReviewDecision
from naijaledger.review.service import get_review_decision
from naijaledger.stories.models import (
    NarrativeStoryDocument,
    StoryCitation,
    StoryNext,
    StoryStep,
    StoryVisualPlaceholder,
)
from naijaledger.stories.service import enqueue_narrative_for_review

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(title: str) -> str:
    base = _SLUG_RE.sub("-", title.lower()).strip("-")
    return (base or "enhancer-story")[:80]


def _stable_story_slug(enhancer: EnhancerDocument) -> str:
    """Unique slug per enhancer to avoid title collisions on republish."""
    return f"{_slugify(enhancer.title)}-{enhancer.id.hex[:8]}"


def _published_lede(enhancer: EnhancerDocument, *, summary_override: str | None) -> str:
    if enhancer.lede and enhancer.lede.strip():
        return enhancer.lede.strip()
    if summary_override and summary_override.strip():
        return summary_override.strip()
    if enhancer.summary and enhancer.summary.strip():
        return enhancer.summary.strip()
    if enhancer.excerpt and enhancer.excerpt.strip():
        return enhancer.excerpt.strip()
    return f"Cited context from {enhancer.title}."


def build_enhancer_narrative_draft(
    enhancer: EnhancerDocument,
    *,
    summary_override: str | None = None,
) -> dict[str, Any]:
    """Return meta.narrative + meta.enhancer; citations use document_id."""
    lede = _published_lede(enhancer, summary_override=summary_override)
    body = summary_override or enhancer.summary or enhancer.excerpt or lede
    citation = StoryCitation(
        id=str(enhancer.document_id),
        label=enhancer.title,
        href=enhancer.outbound_url,
    )
    document = NarrativeStoryDocument(
        slug=_stable_story_slug(enhancer),
        title=enhancer.title,
        lede=lede,
        steps=[
            StoryStep(
                id="source",
                headline=enhancer.title,
                body=body,
                visual=StoryVisualPlaceholder(
                    kind="placeholder",
                    title="Source enhancer",
                    detail=enhancer.category,
                ),
                citations=[citation],
            )
        ],
        next=StoryNext(label="Explore the ledger", to="/explore"),
    )
    enhancer_meta = {
        "enhancer_document_ids": [str(enhancer.id)],
        "fetch_record_ids": [str(enhancer.fetch_record_id)],
        "document_ids": [str(enhancer.document_id)],
        "category": enhancer.category,
        "outbound_links": [{"label": enhancer.title, "url": enhancer.outbound_url}],
    }
    return {
        "narrative": document.model_dump(mode="json"),
        "enhancer": enhancer_meta,
    }


def enqueue_enhancer_for_review(
    connection: Connection,
    enhancer_id: UUID,
    reviewer_prep_meta: dict[str, Any] | None = None,
) -> ReviewDecision:
    """Wrap enqueue_narrative_for_review and merge meta.enhancer last."""
    enhancer = get_enhancer_document(connection, enhancer_id)
    if not enhancer.outbound_url:
        raise EnhancerValidationError("outbound_url is required before enqueue")
    if not (enhancer.summary or enhancer.excerpt or enhancer.lede):
        raise EnhancerValidationError("summary, excerpt, or lede is required before enqueue")

    draft = build_enhancer_narrative_draft(enhancer)
    document = NarrativeStoryDocument.model_validate(draft["narrative"])
    # Stable subject_id = enhancer.id so republish upserts the same story row.
    pending = enqueue_narrative_for_review(
        connection,
        document,
        subject_id=enhancer.id,
    )
    # Apply prep first, then enhancer — enhancer must win on key collisions.
    meta: dict[str, Any] = {}
    if reviewer_prep_meta:
        meta.update(reviewer_prep_meta)
    meta.update(dict(pending.meta or {}))
    meta["enhancer"] = draft["enhancer"]
    connection.execute(
        text(
            """
            UPDATE review_decisions
            SET meta = CAST(:meta AS jsonb), updated_at = now()
            WHERE id = :id
            """
        ),
        {"id": pending.id, "meta": json.dumps(meta)},
    )
    return get_review_decision(connection, pending.id)


def enqueue_enhancer_review_if_needed(
    connection: Connection,
    enhancer_id: UUID,
) -> bool:
    """Enqueue review unless the latest story decision is already closed.

    Returns True when a pending review was created or reused. Returns False
    when the latest review is already decided.
    """
    latest = connection.execute(
        text(
            """
            SELECT decision
            FROM review_decisions
            WHERE subject_type = 'story' AND subject_id = :subject_id
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        ),
        {"subject_id": enhancer_id},
    ).first()
    if latest is not None and latest.decision != "pending":
        return False
    enqueue_enhancer_for_review(connection, enhancer_id)
    return True
