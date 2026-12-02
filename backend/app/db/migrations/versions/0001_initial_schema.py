"""Initial unified schema (Base Doc 8 + Extended Doc 29).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-03
"""

from collections.abc import Sequence

from alembic import context

from app.db.models import Base

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = context.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = context.get_bind()
    Base.metadata.drop_all(bind=bind)
