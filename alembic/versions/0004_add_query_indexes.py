"""Индексы под списки пар, историю и свои сроки.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_lessons_group_date", "lessons", ["group_name", "lesson_date"])
    op.create_index("ix_revisions_lesson_changed", "lesson_revisions", ["lesson_id", "changed_at"])
    op.create_index("ix_deadlines_user", "lesson_deadlines", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_deadlines_user", table_name="lesson_deadlines")
    op.drop_index("ix_revisions_lesson_changed", table_name="lesson_revisions")
    op.drop_index("ix_lessons_group_date", table_name="lessons")
