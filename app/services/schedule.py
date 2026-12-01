from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain import MSK, hhmm, is_session, now_msk
from app.errors import Conflict, NotFound, ScheduleError
from app.models import Lesson, LessonRevision
from app.schemas import LessonCreate, LessonIn, LessonPatch, SyncIn


@dataclass
class Previous:
    lesson_date: object
    start_time: object
    end_time: object
    subject: str
    kind: str
    rooms: str
    teachers: str
    weekday: str


@dataclass
class SyncResult:
    created: int
    updated: int
    removed: int
    restored: int
    unchanged: int
    revisions: list[tuple[LessonRevision, Lesson]]


def get_lesson(db: Session, lesson_id: int) -> Lesson:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        raise NotFound("Пара не найдена")
    return lesson


def create_lesson(db: Session, payload: LessonCreate) -> tuple[Lesson, LessonRevision]:
    now = now_msk()
    lesson = Lesson(
        group_name=payload.group_name,
        lesson_date=payload.lesson_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        subject=payload.subject,
        kind=payload.kind,
        rooms=payload.rooms,
        teachers=payload.teachers,
        weekday=payload.weekday,
        active=True,
        updated_at=now,
    )
    db.add(lesson)
    _flush(db, "Пара на это время уже есть")
    revision = _revision(lesson, "created", None, now)
    db.add(revision)
    db.flush()
    return lesson, revision


def patch_lesson(db: Session, lesson_id: int, payload: LessonPatch) -> Lesson:
    lesson = get_lesson(db, lesson_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise ScheduleError("Нечего менять")
    start = changes.get("start_time", lesson.start_time)
    end = changes.get("end_time", lesson.end_time)
    if end <= start:
        raise ScheduleError("Конец пары должен быть позже начала")
    previous = _previous(lesson)
    for name, value in changes.items():
        setattr(lesson, name, value)
    lesson.updated_at = now_msk()
    revision = _revision(lesson, "updated", previous, lesson.updated_at)
    db.add(revision)
    _flush(db, "Пара на это время уже есть")
    return lesson


def delete_lesson(db: Session, lesson_id: int) -> None:
    lesson = get_lesson(db, lesson_id)
    if not lesson.active:
        raise NotFound("Пара не найдена")
    previous = _previous(lesson)
    lesson.active = False
    lesson.updated_at = now_msk()
    db.add(_revision(lesson, "removed", previous, lesson.updated_at))
    db.flush()


def sync_schedule(db: Session, payload: SyncIn) -> SyncResult:
    if payload.end < payload.start:
        raise ScheduleError("Конец интервала раньше начала")
    seen: dict[tuple, LessonIn] = {}
    for item in payload.lessons:
        if item.lesson_date < payload.start or item.lesson_date > payload.end:
            raise ScheduleError("Пара вне интервала синхронизации")
        key = (item.lesson_date, item.start_time, item.subject)
        if key in seen:
            raise Conflict("В одном обновлении две одинаковые пары")
        seen[key] = item

    rows = db.scalars(
        select(Lesson).where(
            Lesson.group_name == payload.group_name,
            Lesson.lesson_date >= payload.start,
            Lesson.lesson_date <= payload.end,
        )
    ).all()
    by_key = {(row.lesson_date, row.start_time, row.subject): row for row in rows}
    created = updated = removed = restored = unchanged = 0
    revisions: list[tuple[LessonRevision, Lesson]] = []
    now = now_msk()

    for key, item in seen.items():
        row = by_key.get(key)
        if row is None:
            row = _lesson_from(payload.group_name, item, now)
            db.add(row)
            db.flush()
            revision = _revision(row, "created", None, now)
            db.add(revision)
            revisions.append((revision, row))
            created += 1
            continue
        changed = _differs(row, item)
        was_active = row.active
        if not changed and was_active:
            unchanged += 1
            continue
        previous = _previous(row)
        _apply(row, item, now)
        kind = "restored" if not was_active else "updated"
        revision = _revision(row, kind, previous, now)
        db.add(revision)
        revisions.append((revision, row))
        if kind == "restored":
            restored += 1
        else:
            updated += 1

    for key, row in by_key.items():
        if key in seen or not row.active:
            continue
        previous = _previous(row)
        row.active = False
        row.updated_at = now
        revision = _revision(row, "removed", previous, now)
        db.add(revision)
        revisions.append((revision, row))
        removed += 1

    db.flush()
    return SyncResult(created, updated, removed, restored, unchanged, revisions)


def list_revisions(
    db: Session, lesson_id: int, limit: int, offset: int
) -> tuple[list[LessonRevision], int]:
    get_lesson(db, lesson_id)
    from sqlalchemy import func

    total = (
        db.scalar(
            select(func.count())
            .select_from(LessonRevision)
            .where(LessonRevision.lesson_id == lesson_id)
        )
        or 0
    )
    rows = db.scalars(
        select(LessonRevision)
        .where(LessonRevision.lesson_id == lesson_id)
        .order_by(LessonRevision.changed_at.desc(), LessonRevision.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def get_revision(db: Session, revision_id: int) -> tuple[LessonRevision, Lesson]:
    revision = db.get(LessonRevision, revision_id)
    if revision is None:
        raise NotFound("Правка не найдена")
    lesson = get_lesson(db, revision.lesson_id)
    return revision, lesson


def _lesson_from(group_name: str, item: LessonIn, now: datetime) -> Lesson:
    return Lesson(
        group_name=group_name,
        lesson_date=item.lesson_date,
        start_time=item.start_time,
        end_time=item.end_time,
        subject=item.subject,
        kind=item.kind,
        rooms=item.rooms,
        teachers=item.teachers,
        weekday=item.weekday,
        active=True,
        updated_at=now,
    )


def _apply(lesson: Lesson, item: LessonIn, now: datetime) -> None:
    lesson.end_time = item.end_time
    lesson.kind = item.kind
    lesson.rooms = item.rooms
    lesson.teachers = item.teachers
    lesson.weekday = item.weekday
    lesson.active = True
    lesson.updated_at = now


def _differs(lesson: Lesson, item: LessonIn) -> bool:
    return (
        lesson.end_time != item.end_time
        or lesson.kind != item.kind
        or lesson.rooms != item.rooms
        or lesson.teachers != item.teachers
        or lesson.weekday != item.weekday
    )


def _previous(lesson: Lesson) -> Previous:
    return Previous(
        lesson_date=lesson.lesson_date,
        start_time=lesson.start_time,
        end_time=lesson.end_time,
        subject=lesson.subject,
        kind=lesson.kind,
        rooms=lesson.rooms,
        teachers=lesson.teachers,
        weekday=lesson.weekday,
    )


def _revision(
    lesson: Lesson,
    change_kind: str,
    previous: Previous | None,
    changed_at: datetime,
) -> LessonRevision:
    return LessonRevision(
        lesson_id=lesson.id,
        changed_at=changed_at,
        change_kind=change_kind,
        lesson_date=lesson.lesson_date,
        start_time=lesson.start_time,
        end_time=lesson.end_time,
        subject=lesson.subject,
        kind=lesson.kind,
        rooms=lesson.rooms,
        teachers=lesson.teachers,
        weekday=lesson.weekday,
        previous_lesson_date=None if previous is None else previous.lesson_date,
        previous_start_time=None if previous is None else previous.start_time,
        previous_end_time=None if previous is None else previous.end_time,
        previous_subject=None if previous is None else previous.subject,
        previous_kind=None if previous is None else previous.kind,
        previous_rooms=None if previous is None else previous.rooms,
        previous_teachers=None if previous is None else previous.teachers,
        previous_weekday=None if previous is None else previous.weekday,
    )


def _flush(db: Session, message: str) -> None:
    try:
        db.flush()
    except IntegrityError as error:
        raise Conflict(message) from error


def revision_is_session(revision: LessonRevision) -> bool:
    return is_session(revision.kind)


def clock(value: object) -> str | None:
    if value is None:
        return None
    return hhmm(value)


def stamp(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=MSK)
    return value
