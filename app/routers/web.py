from datetime import date, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app.calendar import week_ics
from app.config import get_settings
from app.deps import Db, OptionalUser
from app.domain import as_msk, long_gap_notes, now_msk, today_msk, week_monday
from app.errors import Conflict, NotFound
from app.models import LessonDeadline, LessonNote, User
from app.present import bot_preview, revision_out
from app.services import personal, schedule
from app.services.listing import LessonCard, list_lessons

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))
templates.env.filters["msk"] = lambda value: as_msk(value).strftime("%d.%m.%Y %H:%M")

WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
KIND_TITLE = {
    "created": "Пара появилась",
    "updated": "Пара изменилась",
    "removed": "Пара пропала",
    "restored": "Пара снова в расписании",
}
templates.env.globals["KIND_TITLE"] = KIND_TITLE


def _page(request: Request, name: str, user: User | None, status_code: int = 200, **context):
    return templates.TemplateResponse(
        request,
        name,
        {"user": user, **context},
        status_code=status_code,
    )


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


@router.get("/")
def week(request: Request, db: Db, user: OptionalUser, day: date | None = None):
    anchor = day or today_msk()
    monday = week_monday(anchor)
    sunday = monday + timedelta(days=6)
    rows, _total = list_lessons(
        db,
        group_name=get_settings().group_name,
        date_from=monday,
        date_to=sunday,
        active=True,
        user_id=None if user is None else user.id,
        limit=100,
        offset=0,
    )
    nearest = personal.nearest_deadline(db, user.id, now_msk()) if user is not None else None
    days = []
    for shift in range(7):
        current = monday + timedelta(days=shift)
        lessons = [row for row in rows if row.lesson_date == current]
        notes = long_gap_notes(lessons)
        if notes and nearest is not None:
            notes.append(f"Ближайший срок: до {nearest.when} {nearest.subject} — {nearest.text}.")
        days.append(
            {
                "label": f"{WEEKDAYS[shift]} {current:%d.%m}",
                "lessons": lessons,
                "notes": notes,
            }
        )
    return _page(
        request,
        "week.html",
        user,
        group=get_settings().group_name,
        monday=monday,
        sunday=sunday,
        prev_day=monday - timedelta(days=7),
        next_day=monday + timedelta(days=7),
        days=days,
    )


@router.get("/search")
def search(
    request: Request,
    db: Db,
    user: OptionalUser,
    q: str = "",
    offset: int = Query(default=0, ge=0),
):
    query = q.strip()
    limit = 20
    rows: list = []
    total = 0
    if len(query) >= 2:
        rows, total = list_lessons(
            db,
            group_name=get_settings().group_name,
            date_from=None,
            date_to=None,
            active=True,
            user_id=None if user is None else user.id,
            limit=limit,
            offset=offset,
            q=query,
        )
    return _page(
        request,
        "search.html",
        user,
        q=query,
        lessons=rows,
        total=total,
        limit=limit,
        offset=offset,
        next_offset=offset + limit,
        prev_offset=max(offset - limit, 0),
    )


@router.get("/calendar.ics")
def calendar_file(db: Db, day: date | None = None) -> Response:
    anchor = day or today_msk()
    monday = week_monday(anchor)
    sunday = monday + timedelta(days=6)
    rows, _total = list_lessons(
        db,
        group_name=get_settings().group_name,
        date_from=monday,
        date_to=sunday,
        active=True,
        user_id=None,
        limit=100,
        offset=0,
    )
    body = week_ics(rows, get_settings().group_name)
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bpi2610.ics"'},
    )


@router.get("/login")
def login_form(request: Request, user: OptionalUser):
    if user is not None:
        return _redirect("/")
    return _page(request, "login.html", None, error="")


@router.post("/login/code")
def login_by_code(request: Request, db: Db, code: Annotated[str, Form()]):
    user = personal.consume_login_code(db, code)
    if user is None:
        return _page(
            request, "login.html", None, status_code=401, error="Код не подошёл или уже истёк"
        )
    request.session["user_id"] = user.id
    return _redirect("/")


@router.post("/login")
def login(
    request: Request,
    db: Db,
    telegram_chat_id: Annotated[int, Form()],
    pin: Annotated[str, Form()],
    display_name: Annotated[str, Form()] = "",
):
    user = personal.login_user(db, telegram_chat_id, pin.strip(), display_name.strip())
    if user is None:
        return _page(request, "login.html", None, status_code=401, error="Неверный пин")
    request.session["user_id"] = user.id
    return _redirect("/")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return _redirect("/")


@router.get("/me")
def mine(request: Request, db: Db, user: OptionalUser):
    if user is None:
        return _redirect("/login")
    notes, notes_total = personal.list_notes(db, user, 50, 0)
    deadlines, deadlines_total = personal.list_deadlines(db, user, 50, 0)
    skips, skips_total = personal.list_skips(db, user, 50, 0)
    return _page(
        request,
        "me.html",
        user,
        notes=notes,
        notes_total=notes_total,
        deadlines=deadlines,
        deadlines_total=deadlines_total,
        skips=skips,
        skips_total=skips_total,
    )


@router.get("/lessons/{lesson_id}")
def lesson_page(lesson_id: int, request: Request, db: Db, user: OptionalUser):
    try:
        lesson = schedule.get_lesson(db, lesson_id)
    except NotFound as error:
        return _page(request, "error.html", user, status_code=404, message=str(error))
    rows, _total = list_lessons(
        db,
        group_name=lesson.group_name,
        date_from=lesson.lesson_date,
        date_to=lesson.lesson_date,
        active=None,
        user_id=None if user is None else user.id,
        limit=100,
        offset=0,
    )
    card = next((row for row in rows if row.id == lesson.id), None)
    note = None
    deadline_rows = []
    if user is not None:
        note = db.scalar(
            select(LessonNote).where(
                LessonNote.user_id == user.id, LessonNote.lesson_id == lesson.id
            )
        )
        deadline_rows = db.scalars(
            select(LessonDeadline)
            .where(LessonDeadline.user_id == user.id, LessonDeadline.lesson_id == lesson.id)
            .order_by(LessonDeadline.id)
        ).all()
    revisions, _rev_total = schedule.list_revisions(db, lesson.id, 20, 0)
    shown = [revision_out(row) for row in revisions]
    preview_card = card
    if preview_card is None:
        preview_card = LessonCard(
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
        )
    return _page(
        request,
        "lesson.html",
        user,
        lesson=lesson,
        card=card,
        note=note,
        deadline_rows=deadline_rows,
        revisions=shown,
        preview=bot_preview(preview_card, signed_in=user is not None),
    )


@router.post("/lessons/{lesson_id}/note")
def save_note(lesson_id: int, db: Db, user: OptionalUser, body: Annotated[str, Form()]):
    if user is None:
        return _redirect("/login")
    text = body.strip()
    if text and len(text) <= 2000:
        personal.save_note(db, user, lesson_id, text)
    return _redirect(f"/lessons/{lesson_id}")


@router.post("/lessons/{lesson_id}/deadline")
def save_deadline(lesson_id: int, db: Db, user: OptionalUser, body: Annotated[str, Form()]):
    if user is None:
        return _redirect("/login")
    text = body.strip()
    if text and len(text) <= 500:
        personal.create_deadline(db, user, lesson_id, text)
    return _redirect(f"/lessons/{lesson_id}")


@router.post("/lessons/{lesson_id}/skip")
def do_skip(lesson_id: int, db: Db, user: OptionalUser):
    if user is None:
        return _redirect("/login")
    try:
        personal.skip_lesson(db, user, lesson_id)
    except Conflict:
        pass
    return _redirect(f"/lessons/{lesson_id}")


@router.post("/lessons/{lesson_id}/unskip")
def do_unskip(lesson_id: int, db: Db, user: OptionalUser):
    if user is None:
        return _redirect("/login")
    try:
        personal.unskip_lesson(db, user, lesson_id)
    except NotFound:
        pass
    return _redirect(f"/lessons/{lesson_id}")


@router.post("/notes/{note_id}/delete")
def delete_note(note_id: int, db: Db, user: OptionalUser):
    if user is None:
        return _redirect("/login")
    row = db.scalar(
        select(LessonNote).where(LessonNote.id == note_id, LessonNote.user_id == user.id)
    )
    if row is None:
        return _redirect("/me")
    lesson_id = row.lesson_id
    personal.delete_note(db, user, note_id)
    return _redirect(f"/lessons/{lesson_id}")


@router.post("/deadlines/{deadline_id}/delete")
def delete_deadline(deadline_id: int, db: Db, user: OptionalUser):
    if user is None:
        return _redirect("/login")
    row = db.scalar(
        select(LessonDeadline).where(
            LessonDeadline.id == deadline_id,
            LessonDeadline.user_id == user.id,
        )
    )
    if row is None:
        return _redirect("/me")
    lesson_id = row.lesson_id
    personal.delete_deadline(db, user, deadline_id)
    return _redirect(f"/lessons/{lesson_id}")


@router.get("/revisions/{revision_id}")
def revision_page(revision_id: int, request: Request, db: Db, user: OptionalUser):
    try:
        revision, lesson = schedule.get_revision(db, revision_id)
    except NotFound as error:
        return _page(request, "error.html", user, status_code=404, message=str(error))
    return _page(
        request,
        "revision.html",
        user,
        revision=revision_out(revision),
        lesson=lesson,
        title=KIND_TITLE.get(revision.change_kind, "Правка"),
    )
