"""Replace WhatsApp department/table usage with LinkedIn posts and agent migration.

Revision ID: 0002_linkedin_and_email_sync
Revises: 0001_initial_schema
Create Date: 2026-12-03
"""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "0002_linkedin_and_email_sync"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "linkedin_posts" not in existing_tables:
        op.create_table(
            "linkedin_posts",
            sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
            sa.Column("post_urn", sa.String(128), unique=True, nullable=True),
            sa.Column("author_urn", sa.String(128), nullable=False, server_default="unconfigured"),
            sa.Column("topic", sa.String(255), nullable=False, server_default=""),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("post_type", sa.String(64), nullable=False, server_default="thought_leadership"),
            sa.Column("likes_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("comments_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("impressions_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )

    # Migrate seeded whatsapp department/agent/skills to linkedin safely (FK-safe order)
    bind.execute(
        sa.text(
            "INSERT INTO departments (id, key, name, description, is_dynamic, status, created_at) "
            "SELECT :new_dept_id, 'linkedin', 'LinkedIn Department', "
            "'LinkedIn posting, tech trend briefs, analytics, and approval-gated publishing.', "
            "false, 'active', created_at FROM departments WHERE key = 'whatsapp' "
            "AND NOT EXISTS (SELECT 1 FROM departments WHERE key = 'linkedin')"
        ),
        {"new_dept_id": uuid4()},
    )
    bind.execute(
        sa.text(
            "INSERT INTO agents (id, department_key, role, status, active_version_id, max_concurrent_tasks, created_at) "
            "SELECT 'dept_linkedin', 'linkedin', 'LinkedIn Growth & Content Agent', status, active_version_id, max_concurrent_tasks, created_at "
            "FROM agents WHERE id = 'dept_whatsapp' "
            "AND NOT EXISTS (SELECT 1 FROM agents WHERE id = 'dept_linkedin')"
        )
    )
    bind.execute(sa.text("UPDATE agent_versions SET agent_id = 'dept_linkedin' WHERE agent_id = 'dept_whatsapp'"))
    bind.execute(sa.text("UPDATE agent_budgets SET agent_id = 'dept_linkedin' WHERE agent_id = 'dept_whatsapp'"))
    bind.execute(sa.text("UPDATE agent_skills SET agent_id = 'dept_linkedin' WHERE agent_id = 'dept_whatsapp'"))
    bind.execute(sa.text("UPDATE agent_mcp_permissions SET agent_id = 'dept_linkedin' WHERE agent_id = 'dept_whatsapp'"))
    bind.execute(sa.text("UPDATE tasks SET department_key = 'linkedin', agent_id = 'dept_linkedin' WHERE agent_id = 'dept_whatsapp'"))
    bind.execute(
        sa.text(
            "UPDATE skills SET name = 'linkedin_analysis', "
            "description = 'Analyze LinkedIn trends, new tech topics, and draft approval-gated posts.' "
            "WHERE name = 'whatsapp_analysis' "
            "AND NOT EXISTS (SELECT 1 FROM skills WHERE name = 'linkedin_analysis')"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE agent_skills SET skill_name = 'linkedin_analysis' "
            "WHERE skill_name = 'whatsapp_analysis'"
        )
    )
    bind.execute(sa.text("DELETE FROM agents WHERE id = 'dept_whatsapp'"))
    bind.execute(sa.text("DELETE FROM departments WHERE key = 'whatsapp'"))


def downgrade() -> None:
    op.drop_table("linkedin_posts")
