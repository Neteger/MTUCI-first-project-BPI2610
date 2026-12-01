"""История изменений пары.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lesson_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lesson_id", sa.Integer(), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("change_kind", sa.String(length=20), nullable=False),
        sa.Column("lesson_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("subject", sa.String(length=300), nullable=False),
        sa.Column("kind", sa.String(length=120), nullable=False),
        sa.Column("rooms", sa.String(length=400), nullable=False),
        sa.Column("teachers", sa.String(length=500), nullable=False),
        sa.Column("weekday", sa.String(length=40), nullable=False),
        sa.Column("previous_lesson_date", sa.Date(), nullable=True),
        sa.Column("previous_start_time", sa.Time(), nullable=True),
        sa.Column("previous_end_time", sa.Time(), nullable=True),
        sa.Column("previous_subject", sa.String(length=300), nullable=True),
        sa.Column("previous_kind", sa.String(length=120), nullable=True),
        sa.Column("previous_rooms", sa.String(length=400), nullable=True),
        sa.Column("previous_teachers", sa.String(length=500), nullable=True),
        sa.Column("previous_weekday", sa.String(length=40), nullable=True),
        sa.CheckConstraint(
            "change_kind IN ('created', 'updated', 'removed', 'restored')",
            name="ck_revisions_kind",
        ),
        sa.ForeignKeyConstraint(["lesson_id"], ["lessons.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("lesson_revisions")
