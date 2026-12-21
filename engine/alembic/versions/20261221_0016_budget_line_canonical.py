"""Partial unique key for canonical appropriation budget lines (spec 0066)

Revision ID: 0016_budget_line_canonical
Revises: 0015_enhancer_documents
Create Date: 2026-12-21
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0016_budget_line_canonical"
down_revision: str | None = "0015_enhancer_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("uq_budget_lines_natural", "budget_lines", type_="unique")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_budget_lines_canonical
        ON budget_lines (fiscal_year, agency_id, code, jurisdiction)
        WHERE COALESCE(meta->>'status', '') = 'active'
          AND COALESCE(meta->>'document_role', '') = 'authoritative'
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_budget_lines_canonical")
    # Comparison and superseded rows may share the old natural key. Keep one
    # row per key and suffix the others so the previous unique constraint can return.
    op.execute(
        """
        WITH ranked AS (
            SELECT
                id,
                ROW_NUMBER() OVER (
                    PARTITION BY fiscal_year, agency_id, code, jurisdiction
                    ORDER BY
                        CASE
                            WHEN COALESCE(meta->>'status', '') = 'active'
                             AND COALESCE(meta->>'document_role', '') = 'authoritative'
                            THEN 0
                            ELSE 1
                        END,
                        updated_at DESC,
                        id DESC
                ) AS rn
            FROM budget_lines
        )
        UPDATE budget_lines bl
        SET code = bl.code || '#downgrade-' || bl.id::text
        FROM ranked
        WHERE bl.id = ranked.id
          AND ranked.rn > 1
        """
    )
    op.create_unique_constraint(
        "uq_budget_lines_natural",
        "budget_lines",
        ["fiscal_year", "agency_id", "code", "jurisdiction"],
    )
