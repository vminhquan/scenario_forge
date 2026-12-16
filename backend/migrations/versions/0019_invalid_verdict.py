"""Run verdict INVALID: the run did not test the corner case (wrong collision, incident never started).

Revision ID: 0019_invalid_verdict
Revises: 0018_guest_accounts
"""
from __future__ import annotations

from alembic import op

revision = "0019_invalid_verdict"
down_revision = "0018_guest_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ALTER TYPE ... ADD VALUE cannot run inside the migration transaction on older PostgreSQL.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE run_verdict ADD VALUE IF NOT EXISTS 'INVALID'")


def downgrade() -> None:
    # PostgreSQL cannot drop a value from an enum type; INVALID results become ERROR so the value is unused.
    op.execute("UPDATE run_results SET verdict = 'ERROR' WHERE verdict = 'INVALID'")
