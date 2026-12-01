import secrets
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain import MSK, as_msk, hhmm, lesson_key, now_msk
from app.errors import Conflict, NotFound
from app.models import Lesson, LessonDeadline, LessonNote, LessonSkip, LoginCode, User
from app.schemas import DayOut, DeadlineOut, NearestDeadline, NoteOut, SkipOut
from app.security import hash_pin, verify_pin
from app.services.listing import list_lessons


def register_user(db: Session, telegram_chat_id: int, display_name: str) -> tuple[User, bool]:
    user = db.scalar(select(User).where(User.telegram_chat_id == telegram_chat_id))
    if user is not None:
        if display_name and not user.display_name:
            user.display_name = display_name
        return user, False
    user = User(
        telegram_chat_id=telegram_chat_id,
        display_name=display_name,
        created_at=now_msk(),
    )
    db.add(user)
    db.flush()
    return user, True


def login_user(db: Session, telegram_chat_id: int, pin: str, display_name: str) -> User | None:
    if not 4 <= len(pin) <= 32:
        return None
    user = db.scalar(select(User).where(User.telegram_chat_id == telegram_chat_id))
    if user is None:
        user = User(
            telegram_chat_id=telegram_chat_id,
            display_name=display_name[:120],
            pin_hash=hash_pin(pin),
            created_at=now_msk(),
        )
        db.add(user)
        db.flush()
        return user
    if user.pin_hash is None:
        user.pin_hash = hash_pin(pin)
        if display_name and not user.display_name:
            user.display_name = display_name[:120]
        db.flush()
        return user
    if not verify_pin(pin, user.pin_hash):
        return None
    return user


def issue_login_code(db: Session, user: User) -> LoginCode:
    now = now_msk()
    open_codes = db.scalars(
        select(LoginCode).where(LoginCode.user_id == user.id, LoginCode.used_at.is_(None))
    ).all()
    for previous in open_codes:
        previous.used_at = now
    for _attempt in range(5):
        row = LoginCode(
            user_id=user.id,
            code=f"{secrets.randbelow(1_000_000):06d}",
            expires_at=now + timedelta(minutes=10),
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            continue
        return row
    raise Conflict("Не удалось выдать код")


def consume_login_code(db: Session, code: str) -> User | None:
    cleaned = "".join(ch for ch in code if ch.isdigit())
    if len(cleaned) != 6:
        return None
    row = db.scalar(select(LoginCode).where(LoginCode.code == cleaned))
    now = now_msk()
    if row is None or row.used_at is not None or row.expires_at <= now:
        return None
    user = db.get(User, row.user_id)
    if user is None:
        return None
    row.used_at = now
    db.flush()
    return user


def rename_user(db: Session, user: User, display_name: str) -> User:
    user.display_name = display_name
    db.flush()
    return user


def create_note(db: Session, user: User, lesson_id: int, body: str) -> LessonNote:
    _lesson(db, lesson_id)
    note = LessonNote(
        user_id=user.id,
        lesson_id=lesson_id,
        body=body,
        created_at=now_msk(),
        updated_at=now_msk(),
    )
    db.add(note)
    try:
        db.flush()
    except IntegrityError as error:
        raise Conflict("Заметка к этой паре уже есть") from error
    return note


def save_note(db: Session, user: User, lesson_id: int, body: str) -> LessonNote:
    _lesson(db, lesson_id)
    note = _own(db, LessonNote, user.id, lesson_id)
    if note is None:
        return create_note(db, user, lesson_id, body)
    note.body = body
    note.updated_at = now_msk()
    db.flush()
    return note


def update_note(db: Session, user: User, note_id: int, body: str) -> LessonNote:
    note = _own_by_id(db, LessonNote, user.id, note_id, "Заметка не найдена")
    note.body = body
    note.updated_at = now_msk()
    db.flush()
    return note


def delete_note(db: Session, user: User, note_id: int) -> None:
    note = _own_by_id(db, LessonNote, user.id, note_id, "Заметка не найдена")
    db.delete(note)
    db.flush()


def create_deadline(db: Session, user: User, lesson_id: int, body: str) -> LessonDeadline:
    _lesson(db, lesson_id)
    row = LessonDeadline(
        user_id=user.id,
        lesson_id=lesson_id,
        body=body,
        created_at=now_msk(),
        updated_at=now_msk(),
    )
    db.add(row)
    db.flush()
    return row


def update_deadline(db: Session, user: User, deadline_id: int, body: str) -> LessonDeadline:
    row = _own_by_id(db, LessonDeadline, user.id, deadline_id, "Срок не найден")
    row.body = body
    row.updated_at = now_msk()
    db.flush()
    return row


def delete_deadline(db: Session, user: User, deadline_id: int) -> None:
    row = _own_by_id(db, LessonDeadline, user.id, deadline_id, "Срок не найден")
    db.delete(row)
    db.flush()


def skip_lesson(db: Session, user: User, lesson_id: int) -> LessonSkip:
    _lesson(db, lesson_id)
    row = LessonSkip(user_id=user.id, lesson_id=lesson_id, created_at=now_msk())
    db.add(row)
    try:
        db.flush()
    except IntegrityError as error:
        raise Conflict("Эта пара уже отмечена как «не иду»") from error
    return row


def unskip_lesson(db: Session, user: User, lesson_id: int) -> None:
    row = _own(db, LessonSkip, user.id, lesson_id)
    if row is None:
        raise NotFound("Пометка «не иду» не найдена")
    db.delete(row)
    db.flush()


def list_notes(db: Session, user: User, limit: int, offset: int) -> tuple[list[NoteOut], int]:
    total = (
        db.scalar(select(func.count()).select_from(LessonNote).where(LessonNote.user_id == user.id))
        or 0
    )
    rows = db.execute(
        select(LessonNote, Lesson)
        .join(Lesson, Lesson.id == LessonNote.lesson_id)
        .where(LessonNote.user_id == user.id)
        .order_by(Lesson.lesson_date, Lesson.start_time, LessonNote.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [
        NoteOut(
            id=note.id,
            lesson_id=lesson.id,
            body=note.body,
            lesson_date=lesson.lesson_date,
            start_time=hhmm(lesson.start_time),
            subject=lesson.subject,
        )
        for note, lesson in rows
    ], total


def list_deadlines(
    db: Session, user: User, limit: int, offset: int
) -> tuple[list[DeadlineOut], int]:
    total = (
        db.scalar(
            select(func.count())
            .select_from(LessonDeadline)
            .where(LessonDeadline.user_id == user.id)
        )
        or 0
    )
    rows = db.execute(
        select(LessonDeadline, Lesson)
        .join(Lesson, Lesson.id == LessonDeadline.lesson_id)
        .where(LessonDeadline.user_id == user.id)
        .order_by(Lesson.lesson_date, Lesson.start_time, LessonDeadline.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [
        DeadlineOut(
            id=row.id,
            lesson_id=lesson.id,
            body=row.body,
            lesson_date=lesson.lesson_date,
            start_time=hhmm(lesson.start_time),
            subject=lesson.subject,
        )
        for row, lesson in rows
    ], total


def list_skips(db: Session, user: User, limit: int, offset: int) -> tuple[list[SkipOut], int]:
    total = (
        db.scalar(select(func.count()).select_from(LessonSkip).where(LessonSkip.user_id == user.id))
        or 0
    )
    rows = db.execute(
        select(LessonSkip, Lesson)
        .join(Lesson, Lesson.id == LessonSkip.lesson_id)
        .where(LessonSkip.user_id == user.id)
        .order_by(Lesson.lesson_date, Lesson.start_time, LessonSkip.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [
        SkipOut(
            id=row.id,
            lesson_id=lesson.id,
            lesson_date=lesson.lesson_date,
            start_time=hhmm(lesson.start_time),
            subject=lesson.subject,
        )
        for row, lesson in rows
    ], total


def day_plan(db: Session, user: User, day: date, at: datetime) -> DayOut:
    cards, _total = list_lessons(
        db,
        group_name=get_settings().group_name,
        date_from=day,
        date_to=day,
        active=True,
        user_id=user.id,
        limit=100,
        offset=0,
    )
    moment = as_msk(at)
    return DayOut(
        date=day,
        skipped_keys=[card.key for card in cards if card.skipped],
        items=[
            {
                "key": card.key,
                "label": card.label,
                "lesson_id": card.id,
                "deadlines": card.deadlines,
                "note": card.note,
                "skipped": card.skipped,
            }
            for card in cards
        ],
        nearest_deadline=nearest_deadline(db, user.id, moment),
    )


def nearest_deadline(db: Session, user_id: int, at: datetime) -> NearestDeadline | None:
    rows = db.execute(
        select(LessonDeadline, Lesson)
        .join(Lesson, Lesson.id == LessonDeadline.lesson_id)
        .where(LessonDeadline.user_id == user_id, Lesson.active.is_(True))
        .order_by(Lesson.lesson_date, Lesson.start_time, LessonDeadline.id)
    ).all()
    upcoming: list[tuple[Lesson, str]] = []
    for deadline, lesson in rows:
        start = datetime.combine(lesson.lesson_date, lesson.start_time, tzinfo=MSK)
        if start >= at:
            upcoming.append((lesson, deadline.body))
    if not upcoming:
        return None
    first = upcoming[0][0]
    texts = [body for lesson, body in upcoming if lesson.id == first.id]
    return NearestDeadline(
        when=f"{first.lesson_date:%d.%m} {hhmm(first.start_time)}",
        subject=first.subject,
        text="; ".join(texts),
        key=lesson_key(first.lesson_date, first.start_time, first.subject),
        lesson_id=first.id,
        url=f"/lessons/{first.id}",
    )


def _lesson(db: Session, lesson_id: int) -> Lesson:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        raise NotFound("Пара не найдена")
    return lesson


def _own(db: Session, model: type, user_id: int, lesson_id: int):
    return db.scalar(select(model).where(model.user_id == user_id, model.lesson_id == lesson_id))


def _own_by_id(db: Session, model: type, user_id: int, row_id: int, message: str):
    row = db.scalar(select(model).where(model.id == row_id, model.user_id == user_id))
    if row is None:
        raise NotFound(message)
    return row
