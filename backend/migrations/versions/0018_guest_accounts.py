"""Guest accounts: try Scenario Forge without signing up (docs/24-guest-accounts.md).

Revision ID: 0018_guest_accounts
Revises: 0017_user_llm_credentials
"""
from __future__ import annotations

from alembic import op

revision = "0018_guest_accounts"
down_revision = "0017_user_llm_credentials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ALTER TYPE ... ADD VALUE cannot run inside the migration transaction on older PostgreSQL.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE account_status ADD VALUE IF NOT EXISTS 'GUEST'")


def downgrade() -> None:
    # PostgreSQL cannot drop a value from an enum type; guests are suspended so the value is unused.
    op.execute("UPDATE users SET account_status = 'SUSPENDED' WHERE account_status = 'GUEST'")
