"""Stories enhancer_documents + stories.category (spec 0051)

Revision ID: 0014_enhancer_documents
Revises: 0013_source_ingest_role
Create Date: 2026-12-11

Spec: specs/0051-stories-source-enhancer-ingest.md (Part of #304 / Closes path from #251)
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_enhancer_documents"
down_revision: str | None = "0013_source_ingest_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "enhancer_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("fetch_record_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("outbound_url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("published_at", _TS, nullable=True),
        sa.Column("authors", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("lede", sa.Text(), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("text_policy", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("chamber", sa.Text(), nullable=True),
        sa.Column("event_fingerprint", sa.Text(), nullable=True),
        sa.Column(
            "also_reported_by",
            postgresql.ARRAY(sa.Uuid()),
            nullable=True,
        ),
        sa.Column("summary_model", sa.Text(), nullable=True),
        sa.Column("summary_model_version", sa.Text(), nullable=True),
        sa.Column("raw_extract", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", _TS, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", _TS, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name="fk_enhancer_documents_source_id",
        ),
        sa.ForeignKeyConstraint(
            ["fetch_record_id"],
            ["fetch_records.id"],
            name="fk_enhancer_documents_fetch_record_id",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_enhancer_documents_document_id",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "text_policy IN ('excerpt', 'paraphrase', 'metadata_only')",
            name="ck_enhancer_documents_text_policy",
        ),
        sa.CheckConstraint(
            "category IN ('budget', 'loan', 'procurement', 'oversight')",
            name="ck_enhancer_documents_category",
        ),
        sa.CheckConstraint(
            "chamber IS NULL OR chamber IN ('senate', 'house')",
            name="ck_enhancer_documents_chamber",
        ),
        sa.CheckConstraint(
            "(text_policy <> 'excerpt') OR (excerpt IS NOT NULL)",
            name="ck_enhancer_documents_excerpt_required",
        ),
        sa.CheckConstraint(
            "(text_policy <> 'paraphrase') OR (summary IS NOT NULL)",
            name="ck_enhancer_documents_summary_required",
        ),
        sa.CheckConstraint(
            "excerpt IS NULL OR text_policy = 'excerpt'",
            name="ck_enhancer_documents_excerpt_policy_only",
        ),
    )
    op.create_index(
        "ix_enhancer_documents_source_id",
        "enhancer_documents",
        ["source_id"],
    )
    op.create_index(
        "ix_enhancer_documents_document_id",
        "enhancer_documents",
        ["document_id"],
    )
    op.create_index(
        "ix_enhancer_documents_category",
        "enhancer_documents",
        ["category"],
    )

    op.add_column(
        "stories",
        sa.Column("category", sa.Text(), nullable=True),
    )
    op.create_check_constraint(
        "ck_stories_category",
        "stories",
        "category IS NULL OR category IN ('budget', 'loan', 'procurement', 'oversight')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_stories_category", "stories", type_="check")
    op.drop_column("stories", "category")
    op.drop_index("ix_enhancer_documents_category", table_name="enhancer_documents")
    op.drop_index("ix_enhancer_documents_document_id", table_name="enhancer_documents")
    op.drop_index("ix_enhancer_documents_source_id", table_name="enhancer_documents")
    op.drop_table("enhancer_documents")
