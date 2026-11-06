"""Users' own OpenAI key and model (Cài đặt AI), and whose key served each Agent call.

Revision ID: 0017_user_llm_credentials
Revises: 0016_shared_runtime
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017_user_llm_credentials"
down_revision = "0016_shared_runtime"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_llm_credentials",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("api_key_encrypted", sa.Text(), nullable=False),
        sa.Column("key_hint", sa.String(32), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("agent_calls", sa.Column("llm_source", sa.String(8), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_calls", "llm_source")
    op.drop_table("user_llm_credentials")
