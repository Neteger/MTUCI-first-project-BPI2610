"""Неделя группы в календаре .ics. Время — московское, как на сайте МТУСИ."""

from datetime import UTC, datetime

from app.domain import hhmm
from app.services.listing import LessonCard


def week_ics(lessons: list[LessonCard], group_name: str, stamp: datetime | None = None) -> str:
    moment = stamp or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    stamp_text = moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MTUCI//BPI2610 schedule//RU",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_text(group_name)}",
        "X-WR-TIMEZONE:Europe/Moscow",
        "BEGIN:VTIMEZONE",
        "TZID:Europe/Moscow",
        "BEGIN:STANDARD",
        "DTSTART:19700101T000000",
        "TZOFFSETFROM:+0300",
        "TZOFFSETTO:+0300",
        "TZNAME:MSK",
        "END:STANDARD",
        "END:VTIMEZONE",
    ]
    for lesson in lessons:
        start = lesson.start_time
        end = lesson.end_time
        description = "\n".join(
            [
                f"Группа: {lesson.group_name}",
                f"Вид: {lesson.kind}",
                f"Преподаватели: {lesson.teachers or 'не указаны'}",
            ]
        )
        lines.extend(
            [
                "BEGIN:VEVENT",
                (
                    f"UID:{_text(lesson.group_name)}-{lesson.lesson_date:%Y%m%d}-"
                    f"{hhmm(start).replace(':', '')}-{lesson.id}@mtuci"
                ),
                f"DTSTAMP:{stamp_text}",
                f"DTSTART;TZID=Europe/Moscow:{lesson.lesson_date:%Y%m%d}T{start:%H%M}00",
                f"DTEND;TZID=Europe/Moscow:{lesson.lesson_date:%Y%m%d}T{end:%H%M}00",
                f"SUMMARY:{_text(lesson.subject)}",
                f"LOCATION:{_text(lesson.rooms)}",
                f"DESCRIPTION:{_text(description)}",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def _text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def _fold(line: str) -> str:
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    chunks: list[bytes] = []
    limit = 75
    while raw:
        cut = min(limit, len(raw))
        while cut > 0 and cut < len(raw) and (raw[cut] & 0xC0) == 0x80:
            cut -= 1
        if cut == 0:
            cut = limit
        chunks.append(raw[:cut])
        raw = raw[cut:]
        limit = 74
    text = chunks[0].decode("utf-8")
    for chunk in chunks[1:]:
        text += "\r\n " + chunk.decode("utf-8")
    return text
