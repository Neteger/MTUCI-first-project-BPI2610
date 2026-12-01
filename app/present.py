from app.config import get_settings
from app.domain import hhmm, is_session
from app.models import Lesson, LessonRevision
from app.schemas import LessonOut, LessonPersonalOut, RevisionOut, SyncRevisionOut
from app.services.listing import LessonCard
from app.services.schedule import clock


def public_base() -> str:
    return get_settings().public_base_url.rstrip("/")


def lesson_out(lesson: Lesson | LessonCard) -> LessonOut:
    return LessonOut(
        id=lesson.id,
        group_name=lesson.group_name,
        lesson_date=lesson.lesson_date,
        start_time=hhmm(lesson.start_time),
        end_time=hhmm(lesson.end_time),
        subject=lesson.subject,
        kind=lesson.kind,
        rooms=lesson.rooms,
        teachers=lesson.teachers,
        weekday=lesson.weekday,
        active=lesson.active,
    )


def bot_preview(card: LessonCard, *, signed_in: bool) -> str:
    """Короткий текст напоминания, тем же смыслом, что у бота за 20 минут."""
    place = card.rooms or "аудитория не указана"
    lines = [
        f"Через 20 минут: {hhmm(card.start_time)} {card.subject}",
        f"{card.kind}, {place}",
    ]
    if not signed_in:
        return "\n".join(lines)
    if card.skipped:
        lines.append("Тебе это напоминание не придёт: пара отмечена «не иду».")
        return "\n".join(lines)
    if card.deadlines:
        lines.append("Срок: " + "; ".join(card.deadlines))
    if card.note:
        lines.append(f"Заметка: {card.note}")
    return "\n".join(lines)


def personal_out(card: LessonCard) -> LessonPersonalOut:
    data = lesson_out(card).model_dump()
    return LessonPersonalOut(note=card.note, deadlines=card.deadlines, skipped=card.skipped, **data)


def revision_out(revision: LessonRevision) -> RevisionOut:
    return RevisionOut(
        id=revision.id,
        lesson_id=revision.lesson_id,
        changed_at=revision.changed_at,
        change_kind=revision.change_kind,
        url=f"{public_base()}/revisions/{revision.id}",
        session=is_session(revision.kind),
        date_label=revision.lesson_date.strftime("%d.%m"),
        lesson_date=revision.lesson_date,
        start_time=hhmm(revision.start_time),
        end_time=hhmm(revision.end_time),
        subject=revision.subject,
        kind=revision.kind,
        rooms=revision.rooms,
        teachers=revision.teachers,
        weekday=revision.weekday,
        previous_lesson_date=revision.previous_lesson_date,
        previous_start_time=clock(revision.previous_start_time),
        previous_end_time=clock(revision.previous_end_time),
        previous_subject=revision.previous_subject,
        previous_kind=revision.previous_kind,
        previous_rooms=revision.previous_rooms,
        previous_teachers=revision.previous_teachers,
        previous_weekday=revision.previous_weekday,
    )


def sync_revision_out(revision: LessonRevision, lesson: Lesson) -> SyncRevisionOut:
    return SyncRevisionOut(
        revision_id=revision.id,
        change_kind=revision.change_kind,
        date=lesson.lesson_date,
        date_label=lesson.lesson_date.strftime("%d.%m"),
        start=hhmm(lesson.start_time),
        subject=lesson.subject,
        session=is_session(lesson.kind),
        url=f"{public_base()}/revisions/{revision.id}",
    )
