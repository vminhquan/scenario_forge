"""Session list shows and filters on the maps the cases were generated on, frozen when generation ends.

Revision ID: 0014_builder_generated_maps
Revises: 0013_builder_session_search
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.shared.domain.text import normalize

revision = "0014_builder_generated_maps"
down_revision = "0013_builder_session_search"
branch_labels = None
depends_on = None


def session_search_text(builder_id, title, prompt, maps, tag_names) -> str:
    # Frozen copy of app.modules.builder.service.session_search_text at this revision.
    map_codes = [str(item.get("map_code", "")) for item in maps or []]
    return normalize(" ".join([f"#{builder_id}", title or "", prompt or "", *map_codes, *(tag_names or [])]))


def upgrade() -> None:
    op.add_column("builder_sessions", sa.Column("generated_maps", JSONB(), nullable=False, server_default="[]"))
    bind = op.get_bind()
    # Finished sessions only: a session still GENERATING freezes its maps when it ends.
    sessions = bind.execute(sa.text(
        "SELECT id, title, prompt, tag_names FROM builder_sessions WHERE status <> 'GENERATING'"
    )).mappings().all()
    for row in sessions:
        maps = [
            {"map_code": code, "count": int(total)}
            for code, total in bind.execute(sa.text(
                "SELECT map_code, count(*) FROM test_cases WHERE builder_session_id = :id "
                "GROUP BY map_code ORDER BY count(*) DESC, map_code"
            ), {"id": row["id"]})
        ]
        bind.execute(
            sa.text("UPDATE builder_sessions SET generated_maps = CAST(:maps AS jsonb), search_text = :text WHERE id = :id"),
            {
                "id": row["id"],
                "maps": json.dumps(maps),
                "text": session_search_text(row["id"], row["title"], row["prompt"], maps, row["tag_names"]),
            },
        )
    op.drop_index("idx_builder_session_maps", table_name="builder_sessions")
    op.create_index(
        "idx_builder_session_generated_maps", "builder_sessions", ["generated_maps"],
        postgresql_using="gin", postgresql_ops={"generated_maps": "jsonb_path_ops"},
    )


def downgrade() -> None:
    op.drop_index("idx_builder_session_generated_maps", table_name="builder_sessions")
    op.create_index(
        "idx_builder_session_maps", "builder_sessions", ["maps"],
        postgresql_using="gin", postgresql_ops={"maps": "jsonb_path_ops"},
    )
    op.drop_column("builder_sessions", "generated_maps")
