"""Shared runtime: a project runs either on the system's shared CARLA machine or on its own paired Bridge.

Also stores the replay trace a Bridge records while a test case runs (docs/07-bridge-va-chay-kich-ban.md).

Revision ID: 0016_shared_runtime
Revises: 0015_email_codes
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0016_shared_runtime"
down_revision = "0015_email_codes"
branch_labels = None
depends_on = None

runtime_mode = postgresql.ENUM("SHARED", "OWN", name="runtime_mode", create_type=False)


def upgrade() -> None:
    runtime_mode.create(op.get_bind(), checkfirst=True)
    op.add_column("projects", sa.Column("runtime_mode", runtime_mode, nullable=True))
    op.add_column("bridges", sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("test_suite_runs", sa.Column("target", runtime_mode, nullable=True))
    op.add_column(
        "test_suite_runs",
        sa.Column("bridge_id", sa.BigInteger(), sa.ForeignKey("bridges.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("idx_suite_runs_target", "test_suite_runs", ["target", "id"])
    # Projects already paired keep running on their own Bridge.
    op.execute(
        "UPDATE projects SET runtime_mode = 'OWN' WHERE id IN (SELECT project_id FROM bridge_connections WHERE revoked_at IS NULL)"
    )
    op.execute("UPDATE test_suite_runs SET target = 'OWN' WHERE bridge_connection_id IS NOT NULL")
    # ALTER TYPE ... ADD VALUE cannot run inside the migration transaction on older PostgreSQL.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE artifact_kind ADD VALUE IF NOT EXISTS 'TRACE'")
        op.execute("ALTER TYPE result_artifact_role ADD VALUE IF NOT EXISTS 'TRACE'")


def downgrade() -> None:
    # Enum values TRACE stay: PostgreSQL cannot drop a value from an enum type.
    op.drop_index("idx_suite_runs_target", table_name="test_suite_runs")
    op.drop_column("test_suite_runs", "bridge_id")
    op.drop_column("test_suite_runs", "target")
    op.drop_column("bridges", "is_shared")
    op.drop_column("projects", "runtime_mode")
    runtime_mode.drop(op.get_bind(), checkfirst=True)
