"""Rename generation modes agent2_* to agent_* (the agent2 service is now called agent).

Audit logs keep the value they recorded.

Revision ID: 0020_agent_generation_mode
Revises: 0019_invalid_verdict
"""
from __future__ import annotations

from alembic import op

revision = "0020_agent_generation_mode"
down_revision = "0019_invalid_verdict"
branch_labels = None
depends_on = None


def _rename(old: str, new: str) -> None:
    for table in ("scenario_generations", "agent_calls"):
        op.execute(f"UPDATE {table} SET generation_mode = '{new}' || substr(generation_mode, {len(old) + 1}) "
                   f"WHERE left(generation_mode, {len(old)}) = '{old}'")
    op.execute(f"UPDATE test_cases SET scenario_input = jsonb_set(scenario_input, '{{generation_mode}}', "
               f"to_jsonb('{new}' || substr(scenario_input->>'generation_mode', {len(old) + 1}))) "
               f"WHERE left(scenario_input->>'generation_mode', {len(old)}) = '{old}'")


def upgrade() -> None:
    _rename("agent2_", "agent_")


def downgrade() -> None:
    _rename("agent_", "agent2_")
