"""Search and filters on the Test Case Builder session list (text, status, creator, date, map).

Revision ID: 0013_builder_session_search
Revises: 0012_run_ads
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.shared.domain.text import normalize

revision = "0013_builder_session_search"
down_revision = "0012_run_ads"
branch_labels = None
depends_on = None


def session_search_text(builder_id, title, prompt, maps, tag_names) -> str:
    # Frozen copy of app.modules.builder.service.session_search_text at this revision.
    map_codes = [str(item.get("map_code", "")) for item in maps or []]
    return normalize(" ".join([f"#{builder_id}", title or "", prompt or "", *map_codes, *(tag_names or [])]))


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.add_column("builder_sessions", sa.Column("search_text", sa.Text(), nullable=False, server_default=""))
    # Backfill in Python: normalize() strips Vietnamese diacritics, which SQL unaccent() does not do the same way.
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, title, prompt, maps, tag_names FROM builder_sessions")).mappings().all()
    for row in rows:
        bind.execute(
            sa.text("UPDATE builder_sessions SET search_text = :text WHERE id = :id"),
            {"id": row["id"], "text": session_search_text(row["id"], row["title"], row["prompt"], row["maps"], row["tag_names"])},
        )
    op.create_index(
        "idx_builder_session_search_trgm", "builder_sessions", ["search_text"],
        postgresql_using="gin", postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.create_index(
        "idx_builder_session_maps", "builder_sessions", ["maps"],
        postgresql_using="gin", postgresql_ops={"maps": "jsonb_path_ops"},
    )


def downgrade() -> None:
    op.drop_index("idx_builder_session_maps", table_name="builder_sessions")
    op.drop_index("idx_builder_session_search_trgm", table_name="builder_sessions")
    op.drop_column("builder_sessions", "search_text")
