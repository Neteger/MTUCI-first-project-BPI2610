from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    pin_hash: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LoginCode(Base):
    __tablename__ = "login_codes"
    __table_args__ = (Index("ix_login_codes_user", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    code: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Lesson(Base):
    __tablename__ = "lessons"
    __table_args__ = (
        UniqueConstraint(
            "group_name",
            "lesson_date",
            "start_time",
            "subject",
            name="uq_lessons_slot",
        ),
        CheckConstraint("end_time > start_time", name="ck_lessons_time_order"),
        CheckConstraint("char_length(subject) > 0", name="ck_lessons_subject_present"),
        CheckConstraint("char_length(group_name) > 0", name="ck_lessons_group_present"),
        Index("ix_lessons_group_date", "group_name", "lesson_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_name: Mapped[str] = mapped_column(String(40), nullable=False)
    lesson_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(nullable=False)
    end_time: Mapped[time] = mapped_column(nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    kind: Mapped[str] = mapped_column(String(120), nullable=False)
    rooms: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    teachers: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    weekday: Mapped[str] = mapped_column(String(40), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LessonRevision(Base):
    __tablename__ = "lesson_revisions"
    __table_args__ = (Index("ix_revisions_lesson_changed", "lesson_id", "changed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    change_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    lesson_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(nullable=False)
    end_time: Mapped[time] = mapped_column(nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    kind: Mapped[str] = mapped_column(String(120), nullable=False)
    rooms: Mapped[str] = mapped_column(String(400), nullable=False)
    teachers: Mapped[str] = mapped_column(String(500), nullable=False)
    weekday: Mapped[str] = mapped_column(String(40), nullable=False)
    previous_lesson_date: Mapped[date | None] = mapped_column(Date)
    previous_start_time: Mapped[time | None] = mapped_column()
    previous_end_time: Mapped[time | None] = mapped_column()
    previous_subject: Mapped[str | None] = mapped_column(String(300))
    previous_kind: Mapped[str | None] = mapped_column(String(120))
    previous_rooms: Mapped[str | None] = mapped_column(String(400))
    previous_teachers: Mapped[str | None] = mapped_column(String(500))
    previous_weekday: Mapped[str | None] = mapped_column(String(40))


class LessonNote(Base):
    __tablename__ = "lesson_notes"
    __table_args__ = (
        UniqueConstraint("user_id", "lesson_id", name="uq_notes_user_lesson"),
        CheckConstraint(
            "char_length(body) BETWEEN 1 AND 2000",
            name="ck_notes_body_length",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )
    body: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LessonDeadline(Base):
    __tablename__ = "lesson_deadlines"
    __table_args__ = (
        CheckConstraint(
            "char_length(body) BETWEEN 1 AND 500",
            name="ck_deadlines_body_length",
        ),
        Index("ix_deadlines_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )
    body: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LessonSkip(Base):
    __tablename__ = "lesson_skips"
    __table_args__ = (UniqueConstraint("user_id", "lesson_id", name="uq_skips_user_lesson"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
