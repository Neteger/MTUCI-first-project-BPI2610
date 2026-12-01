"""Настоящее расписание БПИ2610 из снимка бота и три учебные пометки.

Снимок лежит в fixtures/bpi2610.json. Повторный запуск заменяет пары группы
и заново ставит демо-срок, заметку и «не иду» на конкретные пары этого снимка.
"""

import json
from datetime import date, time
from pathlib import Path

from app.config import get_settings
from app.models import Lesson, User
from app.schemas import SyncIn
from app.security import hash_pin
from app.services.personal import create_deadline, create_note, skip_lesson
from app.services.schedule import sync_schedule
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import sessionmaker

DEMO_CHAT = 1001
DEMO_PIN = "1234"
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "bpi2610.json"
MARKS = (
    (date(2026, 12, 1), "Физика", "deadline", "повторить формулы перед лекцией"),
    (date(2026, 12, 2), "Физическая культура и спорт", "note", "форма в сумке"),
    (date(2026, 12, 3), "История России", "skip", ""),
)


def _clock(value: str) -> time:
    hours, minutes = (int(part) for part in value.split(":"))
    return time(hours, minutes)


def _lessons() -> list[dict]:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    items = []
    for row in raw:
        start = _clock(row["start"])
        end = _clock(row["end"])
        if end <= start:
            continue
        items.append(
            {
                "lesson_date": date.fromisoformat(row["date"]),
                "start_time": start,
                "end_time": end,
                "subject": row["subject"],
                "kind": row["kind"],
                "rooms": ", ".join(row["rooms"]),
                "teachers": ", ".join(row["teachers"]),
                "weekday": row["weekday"],
            }
        )
    return items


def main() -> None:
    engine = create_engine(get_settings().database_url)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    group = get_settings().group_name
    items = _lessons()
    start = min(item["lesson_date"] for item in items)
    end = max(item["lesson_date"] for item in items)
    session.execute(delete(Lesson).where(Lesson.group_name == group))
    sync_schedule(session, SyncIn(group_name=group, start=start, end=end, lessons=items))

    user = session.scalar(select(User).where(User.telegram_chat_id == DEMO_CHAT))
    if user is None:
        user = User(
            telegram_chat_id=DEMO_CHAT,
            display_name="Ярослав",
            pin_hash=hash_pin(DEMO_PIN),
        )
        session.add(user)
        session.flush()
    elif user.pin_hash is None:
        user.pin_hash = hash_pin(DEMO_PIN)
        user.display_name = user.display_name or "Ярослав"

    for lesson_date, subject, kind, body in MARKS:
        lesson = session.scalar(
            select(Lesson)
            .where(
                Lesson.group_name == group,
                Lesson.lesson_date == lesson_date,
                Lesson.subject == subject,
                Lesson.active.is_(True),
            )
            .order_by(Lesson.start_time)
        )
        if lesson is None:
            continue
        if kind == "deadline":
            create_deadline(session, user, lesson.id, body)
        elif kind == "note":
            create_note(session, user, lesson.id, body)
        else:
            skip_lesson(session, user, lesson.id)
    session.commit()
    session.close()
    print(f"В базе {len(items)} пар БПИ2610, с {start:%d.%m.%Y} по {end:%d.%m.%Y}.")
    print("Вход: чат 1001, пин 1234.")


if __name__ == "__main__":
    main()
