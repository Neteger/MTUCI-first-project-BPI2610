import json
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from app.domain import hhmm, lesson_key
from app.models import Lesson, LessonDeadline, LessonNote, LessonSkip


@dataclass
class LessonCard:
    id: int
    group_name: str
    lesson_date: date
    start_time: object
    end_time: object
    subject: str
    kind: str
    rooms: str
    teachers: str
    weekday: str
    active: bool
    note: str | None = None
    deadlines: list[str] = field(default_factory=list)
    skipped: bool = False

    @property
    def key(self) -> str:
        return lesson_key(self.lesson_date, self.start_time, self.subject)

    @property
    def label(self) -> str:
        return f"{hhmm(self.start_time)} {self.subject}"


def _needles(q: str | None) -> list[str]:
    if q is None:
        return []
    cleaned = q.strip().replace("\\", "").replace("%", "").replace("_", "")
    if len(cleaned) < 2:
        return []
    needles = [f"%{cleaned}%"]
    if len(cleaned) >= 6:
        needles.append(f"%{cleaned[:-1]}%")
    return needles


def _bodies(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        loaded = json.loads(value)
        return [str(item) for item in loaded]
    return [str(item) for item in value]


def _card(
    lesson: Lesson, note: str | None = None, deadlines: object = None, skip_id: int | None = None
) -> LessonCard:
    return LessonCard(
        id=lesson.id,
        group_name=lesson.group_name,
        lesson_date=lesson.lesson_date,
        start_time=lesson.start_time,
        end_time=lesson.end_time,
        subject=lesson.subject,
        kind=lesson.kind,
        rooms=lesson.rooms,
        teachers=lesson.teachers,
        weekday=lesson.weekday,
        active=lesson.active,
        note=note,
        deadlines=_bodies(deadlines),
        skipped=skip_id is not None,
    )


def list_lessons(
    db: Session,
    *,
    group_name: str,
    date_from: date | None,
    date_to: date | None,
    active: bool | None,
    user_id: int | None,
    limit: int,
    offset: int,
    q: str | None = None,
) -> tuple[list[LessonCard], int]:
    filters = [Lesson.group_name == group_name]
    if date_from is not None:
        filters.append(Lesson.lesson_date >= date_from)
    if date_to is not None:
        filters.append(Lesson.lesson_date <= date_to)
    if active is not None:
        filters.append(Lesson.active.is_(active))
    if q is not None and q.strip():
        needles = _needles(q)
        if not needles:
            filters.append(Lesson.id.is_(None))
        else:
            filters.append(
                or_(
                    *(
                        column.ilike(needle)
                        for needle in needles
                        for column in (Lesson.subject, Lesson.teachers, Lesson.rooms)
                    )
                )
            )
    total = db.scalar(select(func.count()).select_from(Lesson).where(*filters)) or 0
    order = (Lesson.lesson_date, Lesson.start_time, Lesson.id)
    if user_id is None:
        rows = db.scalars(
            select(Lesson).where(*filters).order_by(*order).limit(limit).offset(offset)
        ).all()
        return [_card(row) for row in rows], total

    deadlines = (
        select(
            LessonDeadline.lesson_id.label("lesson_id"),
            func.json_agg(aggregate_order_by(LessonDeadline.body, LessonDeadline.id)).label(
                "bodies"
            ),
        )
        .where(LessonDeadline.user_id == user_id)
        .group_by(LessonDeadline.lesson_id)
        .subquery()
    )
    query = (
        select(Lesson, LessonNote.body, deadlines.c.bodies, LessonSkip.id)
        .outerjoin(
            LessonNote, (LessonNote.lesson_id == Lesson.id) & (LessonNote.user_id == user_id)
        )
        .outerjoin(
            LessonSkip, (LessonSkip.lesson_id == Lesson.id) & (LessonSkip.user_id == user_id)
        )
        .outerjoin(deadlines, deadlines.c.lesson_id == Lesson.id)
        .where(*filters)
        .order_by(*order)
        .limit(limit)
        .offset(offset)
    )
    return [
        _card(lesson, note, bodies, skip_id)
        for lesson, note, bodies, skip_id in db.execute(query).all()
    ], total
