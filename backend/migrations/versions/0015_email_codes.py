"""One-time email codes for sign-up verification and password reset.

Revision ID: 0015_email_codes
Revises: 0014_builder_generated_maps
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015_email_codes"
down_revision = "0014_builder_generated_maps"
branch_labels = None
depends_on = None

purpose = postgresql.ENUM("REGISTER", "RESET_PASSWORD", name="email_code_purpose", create_type=False)


def upgrade() -> None:
    purpose.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "email_codes",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("purpose", purpose, nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("idx_email_code_lookup", "email_codes", ["email", "purpose", "created_at"])


def downgrade() -> None:
    op.drop_index("idx_email_code_lookup", table_name="email_codes")
    op.drop_table("email_codes")
    purpose.drop(op.get_bind(), checkfirst=True)
