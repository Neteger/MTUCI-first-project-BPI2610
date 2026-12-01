from datetime import date, datetime, time, timedelta, timezone

MSK = timezone(timedelta(hours=3))

SESSION_MARKERS = (
    "Зачёт",
    "Дифференцированный зачёт",
    "Экзамен",
    "Защита",
    "ГАК",
    "Пересдача",
)


def now_msk() -> datetime:
    return datetime.now(MSK)


def today_msk() -> date:
    return now_msk().date()


def hhmm(value: time) -> str:
    return value.strftime("%H:%M")


def lesson_key(lesson_date: date, start: time, subject: str) -> str:
    return f"{lesson_date.isoformat()}|{hhmm(start)}|{subject}"


def is_session(kind: str) -> bool:
    return any(marker in kind for marker in SESSION_MARKERS)


def as_msk(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=MSK)
    return moment.astimezone(MSK)


def week_monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


GAP_LONGER_THAN_ONE_PAIR = timedelta(minutes=100)


def long_gap_notes(lessons: list) -> list[str]:
    """Окна длиннее одной пары. «Не иду» в свой день не считается."""
    attending = [lesson for lesson in lessons if not getattr(lesson, "skipped", False)]
    attending.sort(key=lambda lesson: (lesson.start_time, lesson.subject))
    notes: list[str] = []
    for index in range(len(attending) - 1):
        previous = attending[index]
        nxt = attending[index + 1]
        gap = datetime.combine(nxt.lesson_date, nxt.start_time) - datetime.combine(
            previous.lesson_date, previous.end_time
        )
        if gap >= GAP_LONGER_THAN_ONE_PAIR:
            notes.append(
                "Между "
                f"{previous.end_time.strftime('%H:%M')} и {nxt.start_time.strftime('%H:%M')} "
                "окно больше одной пары."
            )
    return notes
