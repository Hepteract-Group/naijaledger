"""Award place pins + site_evidence quarantine table

Revision ID: 0014_site_evidence
Revises: 0013_source_ingest_role
Create Date: 2026-12-11

Spec: specs/0054-site-evidence-mvp.md (Part of #274; #275 #279)
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_site_evidence"
down_revision: str | None = "0013_source_ingest_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("awards", sa.Column("place_lat", sa.Numeric(9, 6), nullable=True))
    op.add_column("awards", sa.Column("place_lng", sa.Numeric(9, 6), nullable=True))
    op.add_column("awards", sa.Column("place_address", sa.Text(), nullable=True))
    op.add_column(
        "awards",
        sa.Column(
            "place_confidence",
            sa.Text(),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_awards_place_confidence",
        "awards",
        "place_confidence IN ('manual', 'geocoded', 'unknown')",
    )
    op.create_check_constraint(
        "ck_awards_place_lat_lng_pair",
        "awards",
        "(place_lat IS NULL AND place_lng IS NULL) "
        "OR (place_lat IS NOT NULL AND place_lng IS NOT NULL)",
    )

    op.create_table(
        "site_evidence",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("award_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("device_hash", sa.Text(), nullable=False),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column("capture_lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("capture_lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("capture_at", _TS, nullable=True),
        sa.Column(
            "exif_stripped",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Text(),
            server_default=sa.text("'submitted'"),
            nullable=False,
        ),
        sa.Column("mod_reason", sa.Text(), nullable=True),
        sa.Column("moderated_at", _TS, nullable=True),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", _TS, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", _TS, server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["award_id"], ["awards.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "status IN ('submitted', 'rejected', 'hold_escalate', 'published_sighting')",
            name="ck_site_evidence_status",
        ),
        sa.CheckConstraint(
            "caption IS NULL OR char_length(caption) <= 280",
            name="ck_site_evidence_caption_len",
        ),
        sa.CheckConstraint(
            "char_length(btrim(device_hash)) >= 32",
            name="ck_site_evidence_device_hash_len",
        ),
    )
    op.create_index("ix_site_evidence_award_id", "site_evidence", ["award_id"])
    op.create_index("ix_site_evidence_status", "site_evidence", ["status"])
    op.create_index(
        "ix_site_evidence_award_device",
        "site_evidence",
        ["award_id", "device_hash"],
    )


def downgrade() -> None:
    op.drop_index("ix_site_evidence_award_device", table_name="site_evidence")
    op.drop_index("ix_site_evidence_status", table_name="site_evidence")
    op.drop_index("ix_site_evidence_award_id", table_name="site_evidence")
    op.drop_table("site_evidence")
    op.drop_constraint("ck_awards_place_lat_lng_pair", "awards", type_="check")
    op.drop_constraint("ck_awards_place_confidence", "awards", type_="check")
    op.drop_column("awards", "place_confidence")
    op.drop_column("awards", "place_address")
    op.drop_column("awards", "place_lng")
    op.drop_column("awards", "place_lat")
