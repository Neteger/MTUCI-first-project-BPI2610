from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.config import get_settings
from app.deps import Bot, Db, Viewer
from app.domain import hhmm, now_msk
from app.present import lesson_out, personal_out, public_base, revision_out, sync_revision_out
from app.schemas import (
    DayOut,
    DeadlineBody,
    DeadlineOut,
    LessonCreate,
    LessonOut,
    LessonPatch,
    LessonPersonalOut,
    LoginCodeOut,
    MarkBody,
    NoteOut,
    Page,
    RevisionOut,
    SkipOut,
    SyncIn,
    SyncOut,
    UserCreate,
    UserOut,
    UserPatch,
)
from app.services import personal, schedule
from app.services.listing import list_lessons

router = APIRouter(prefix="/api")


class LessonPage(Page[LessonOut]):
    pass


class PersonalLessonPage(Page[LessonPersonalOut]):
    pass


class RevisionPage(Page[RevisionOut]):
    pass


class NotePage(Page[NoteOut]):
    pass


class DeadlinePage(Page[DeadlineOut]):
    pass


class SkipPage(Page[SkipOut]):
    pass


@router.post("/users", response_model=UserOut)
def create_user(payload: UserCreate, db: Db, _: Bot, response: Response) -> UserOut:
    user, created = personal.register_user(db, payload.telegram_chat_id, payload.display_name)
    response.status_code = 201 if created else 200
    return UserOut(
        id=user.id, telegram_chat_id=user.telegram_chat_id, display_name=user.display_name
    )


@router.get("/me", response_model=UserOut)
def me(user: Viewer) -> UserOut:
    return UserOut(
        id=user.id, telegram_chat_id=user.telegram_chat_id, display_name=user.display_name
    )


@router.post("/me/login-code", response_model=LoginCodeOut)
def login_code(db: Db, user: Viewer) -> LoginCodeOut:
    row = personal.issue_login_code(db, user)
    return LoginCodeOut(
        code=row.code,
        url=f"{public_base()}/login",
        expires_at=row.expires_at,
    )


@router.patch("/me", response_model=UserOut)
def patch_me(payload: UserPatch, db: Db, user: Viewer) -> UserOut:
    personal.rename_user(db, user, payload.display_name)
    return UserOut(
        id=user.id, telegram_chat_id=user.telegram_chat_id, display_name=user.display_name
    )


@router.get("/lessons", response_model=LessonPage)
def lessons(
    db: Db,
    group_name: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    active: bool = True,
    q: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> LessonPage:
    rows, total = list_lessons(
        db,
        group_name=group_name or get_settings().group_name,
        date_from=date_from,
        date_to=date_to,
        active=active,
        user_id=None,
        limit=limit,
        offset=offset,
        q=q,
    )
    return LessonPage(
        items=[lesson_out(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/me/lessons", response_model=PersonalLessonPage)
def my_lessons(
    db: Db,
    user: Viewer,
    group_name: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    active: bool = True,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PersonalLessonPage:
    rows, total = list_lessons(
        db,
        group_name=group_name or get_settings().group_name,
        date_from=date_from,
        date_to=date_to,
        active=active,
        user_id=user.id,
        limit=limit,
        offset=offset,
    )
    return PersonalLessonPage(
        items=[personal_out(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/me/day", response_model=DayOut)
def my_day(
    db: Db,
    user: Viewer,
    day: Annotated[date, Query(alias="date")],
    at: datetime | None = None,
) -> DayOut:
    return personal.day_plan(db, user, day, now_msk() if at is None else at)


@router.get("/lessons/{lesson_id}", response_model=LessonOut)
def one_lesson(lesson_id: int, db: Db) -> LessonOut:
    return lesson_out(schedule.get_lesson(db, lesson_id))


@router.post("/lessons", response_model=LessonOut, status_code=201)
def add_lesson(payload: LessonCreate, db: Db, _: Bot) -> LessonOut:
    lesson, _revision = schedule.create_lesson(db, payload)
    return lesson_out(lesson)


@router.patch("/lessons/{lesson_id}", response_model=LessonOut)
def change_lesson(lesson_id: int, payload: LessonPatch, db: Db, _: Bot) -> LessonOut:
    return lesson_out(schedule.patch_lesson(db, lesson_id, payload))


@router.delete("/lessons/{lesson_id}", status_code=204)
def remove_lesson(lesson_id: int, db: Db, _: Bot) -> Response:
    schedule.delete_lesson(db, lesson_id)
    return Response(status_code=204)


@router.get("/lessons/{lesson_id}/revisions", response_model=RevisionPage)
def lesson_revisions(
    lesson_id: int,
    db: Db,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> RevisionPage:
    rows, total = schedule.list_revisions(db, lesson_id, limit, offset)
    return RevisionPage(
        items=[revision_out(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/revisions/{revision_id}", response_model=RevisionOut)
def one_revision(revision_id: int, db: Db) -> RevisionOut:
    revision, _lesson = schedule.get_revision(db, revision_id)
    return revision_out(revision)


@router.post("/schedule/sync", response_model=SyncOut)
def sync(payload: SyncIn, db: Db, _: Bot) -> SyncOut:
    result = schedule.sync_schedule(db, payload)
    return SyncOut(
        created=result.created,
        updated=result.updated,
        removed=result.removed,
        restored=result.restored,
        unchanged=result.unchanged,
        revisions=[sync_revision_out(revision, lesson) for revision, lesson in result.revisions],
    )


@router.get("/me/notes", response_model=NotePage)
def notes(
    db: Db,
    user: Viewer,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> NotePage:
    items, total = personal.list_notes(db, user, limit, offset)
    return NotePage(items=items, total=total, limit=limit, offset=offset)


@router.post("/lessons/{lesson_id}/note", response_model=NoteOut, status_code=201)
def add_note(lesson_id: int, payload: MarkBody, db: Db, user: Viewer) -> NoteOut:
    note = personal.create_note(db, user, lesson_id, payload.body)
    lesson = schedule.get_lesson(db, lesson_id)
    return NoteOut(
        id=note.id,
        lesson_id=lesson.id,
        body=note.body,
        lesson_date=lesson.lesson_date,
        start_time=hhmm(lesson.start_time),
        subject=lesson.subject,
    )


@router.patch("/notes/{note_id}", response_model=NoteOut)
def change_note(note_id: int, payload: MarkBody, db: Db, user: Viewer) -> NoteOut:
    note = personal.update_note(db, user, note_id, payload.body)
    lesson = schedule.get_lesson(db, note.lesson_id)
    return NoteOut(
        id=note.id,
        lesson_id=lesson.id,
        body=note.body,
        lesson_date=lesson.lesson_date,
        start_time=hhmm(lesson.start_time),
        subject=lesson.subject,
    )


@router.delete("/notes/{note_id}", status_code=204)
def remove_note(note_id: int, db: Db, user: Viewer) -> Response:
    personal.delete_note(db, user, note_id)
    return Response(status_code=204)


@router.get("/me/deadlines", response_model=DeadlinePage)
def deadlines(
    db: Db,
    user: Viewer,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DeadlinePage:
    items, total = personal.list_deadlines(db, user, limit, offset)
    return DeadlinePage(items=items, total=total, limit=limit, offset=offset)


@router.post("/lessons/{lesson_id}/deadline", response_model=DeadlineOut, status_code=201)
def add_deadline(lesson_id: int, payload: DeadlineBody, db: Db, user: Viewer) -> DeadlineOut:
    row = personal.create_deadline(db, user, lesson_id, payload.body)
    lesson = schedule.get_lesson(db, lesson_id)
    return DeadlineOut(
        id=row.id,
        lesson_id=lesson.id,
        body=row.body,
        lesson_date=lesson.lesson_date,
        start_time=hhmm(lesson.start_time),
        subject=lesson.subject,
    )


@router.patch("/deadlines/{deadline_id}", response_model=DeadlineOut)
def change_deadline(deadline_id: int, payload: DeadlineBody, db: Db, user: Viewer) -> DeadlineOut:
    row = personal.update_deadline(db, user, deadline_id, payload.body)
    lesson = schedule.get_lesson(db, row.lesson_id)
    return DeadlineOut(
        id=row.id,
        lesson_id=lesson.id,
        body=row.body,
        lesson_date=lesson.lesson_date,
        start_time=hhmm(lesson.start_time),
        subject=lesson.subject,
    )


@router.delete("/deadlines/{deadline_id}", status_code=204)
def remove_deadline(deadline_id: int, db: Db, user: Viewer) -> Response:
    personal.delete_deadline(db, user, deadline_id)
    return Response(status_code=204)


@router.get("/me/skips", response_model=SkipPage)
def skips(
    db: Db,
    user: Viewer,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> SkipPage:
    items, total = personal.list_skips(db, user, limit, offset)
    return SkipPage(items=items, total=total, limit=limit, offset=offset)


@router.post("/lessons/{lesson_id}/skip", response_model=SkipOut, status_code=201)
def add_skip(lesson_id: int, db: Db, user: Viewer) -> SkipOut:
    row = personal.skip_lesson(db, user, lesson_id)
    lesson = schedule.get_lesson(db, lesson_id)
    return SkipOut(
        id=row.id,
        lesson_id=lesson.id,
        lesson_date=lesson.lesson_date,
        start_time=hhmm(lesson.start_time),
        subject=lesson.subject,
    )


@router.delete("/lessons/{lesson_id}/skip", status_code=204)
def remove_skip(lesson_id: int, db: Db, user: Viewer) -> Response:
    personal.unskip_lesson(db, user, lesson_id)
    return Response(status_code=204)
