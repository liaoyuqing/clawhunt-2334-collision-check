"""leads table, users table, pg_trgm GIN index

Revision ID: 0001_leads_trgm
Revises:
Create Date: 2026-12-07
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_leads_trgm"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("display_name", sa.String(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "leads",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("company_name_norm", sa.String(length=200), nullable=False),
        sa.Column("uscc", sa.String(length=32), nullable=True),
        sa.Column("contact_mobile_hash", sa.String(length=64), nullable=True),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_public_pool", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("stage", sa.String(length=32), server_default=sa.text("'new'"), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("lost_closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # Equality lookups (rules 1-3): partial btrees, soft-deleted rows excluded.
    op.execute(
        "CREATE INDEX ix_leads_org_uscc ON leads (org_id, uscc) WHERE deleted_at IS NULL"
    )
    op.execute(
        "CREATE INDEX ix_leads_org_mobile_hash ON leads (org_id, contact_mobile_hash) "
        "WHERE deleted_at IS NULL"
    )
    op.execute(
        "CREATE INDEX ix_leads_org_name_norm ON leads (org_id, company_name_norm) "
        "WHERE deleted_at IS NULL"
    )

    # Rule 4: pg_trgm GIN index for similarity (%) and containment (LIKE).
    op.execute(
        "CREATE INDEX ix_leads_company_name_norm_trgm ON leads "
        "USING gin (company_name_norm gin_trgm_ops) WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    op.drop_table("leads")
    op.drop_table("users")
    # The pg_trgm extension is left in place: it is shared by the database.

