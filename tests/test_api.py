from datetime import date, time

import pytest
from app.db import SessionLocal, engine
from app.models import Lesson
from app.services import schedule as schedule_service
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError


def lesson(**overrides) -> dict:
    body = {
        "group_name": "БПИ2610",
        "lesson_date": "2026-12-01",
        "start_time": "09:00",
        "end_time": "10:30",
        "subject": "Программирование",
        "kind": "Практическое занятие",
        "rooms": "Н-301",
        "teachers": "Преподаватель",
        "weekday": "Вторник",
    }
    body.update(overrides)
    return body


def test_lesson_crud_and_statuses(client, bot_headers):
    denied = client.post("/api/lessons", json=lesson())
    assert denied.status_code == 401

    created = client.post("/api/lessons", headers=bot_headers, json=lesson())
    assert created.status_code == 201
    lesson_id = created.json()["id"]

    listed = client.get("/api/lessons")
    assert listed.status_code == 200
    page = listed.json()
    assert page["total"] == 1
    assert page["items"][0]["subject"] == "Программирование"
    assert "note" not in page["items"][0]

    changed = client.patch(
        f"/api/lessons/{lesson_id}",
        headers=bot_headers,
        json={"rooms": "Н-410"},
    )
    assert changed.status_code == 200
    assert changed.json()["rooms"] == "Н-410"

    history = client.get(f"/api/lessons/{lesson_id}/revisions")
    assert history.status_code == 200
    kinds = [item["change_kind"] for item in history.json()["items"]]
    assert "created" in kinds
    assert "updated" in kinds
    updated = next(item for item in history.json()["items"] if item["change_kind"] == "updated")
    assert updated["previous_rooms"] == "Н-301"
    assert updated["rooms"] == "Н-410"
    assert updated["url"].endswith(f"/revisions/{updated['id']}")

    missing = client.patch("/api/lessons/999", headers=bot_headers, json={"rooms": "Н-1"})
    assert missing.status_code == 404

    removed = client.delete(f"/api/lessons/{lesson_id}", headers=bot_headers)
    assert removed.status_code == 204
    assert client.get("/api/lessons").json()["total"] == 0
    assert client.get(f"/api/lessons/{lesson_id}").json()["active"] is False
    again = client.delete(f"/api/lessons/{lesson_id}", headers=bot_headers)
    assert again.status_code == 404


def test_invalid_time_is_422(client, bot_headers):
    response = client.post(
        "/api/lessons",
        headers=bot_headers,
        json=lesson(start_time="12:00", end_time="11:00"),
    )
    assert response.status_code == 422


def test_database_rejects_a_backwards_pair():
    db = SessionLocal()
    db.add(
        Lesson(
            group_name="БПИ2610",
            lesson_date=date(2026, 12, 1),
            start_time=time(12, 0),
            end_time=time(11, 0),
            subject="Программирование",
            kind="Лекция",
            rooms="",
            teachers="",
            weekday="Вторник",
            active=True,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.close()


def test_search_matches_room_and_paginates(client, bot_headers):
    for hour, room in ((9, "Н-101"), (10, "Н-101"), (11, "Н-202")):
        response = client.post(
            "/api/lessons",
            headers=bot_headers,
            json=lesson(
                subject=f"Пара {hour}",
                start_time=f"{hour:02d}:00",
                end_time=f"{hour:02d}:30",
                rooms=room,
            ),
        )
        assert response.status_code == 201
    found = client.get("/api/lessons", params={"q": "Н-101", "limit": 1})
    assert found.status_code == 200
    body = found.json()
    assert body["total"] == 2
    assert len(body["items"]) == 1
    assert body["items"][0]["rooms"] == "Н-101"
    assert client.get("/api/lessons", params={"q": "Н"}).json()["total"] == 0
    cyber = client.post(
        "/api/lessons",
        headers=bot_headers,
        json=lesson(subject="Основы кибернетики", lesson_date="2026-12-02"),
    )
    assert cyber.status_code == 201
    titled = client.get("/api/lessons", params={"q": "кибернетика"})
    assert titled.json()["total"] == 1
    assert titled.json()["items"][0]["subject"] == "Основы кибернетики"


def test_pagination(client, bot_headers):
    for hour in (9, 10, 11):
        response = client.post(
            "/api/lessons",
            headers=bot_headers,
            json=lesson(
                subject=f"Пара {hour}",
                start_time=f"{hour:02d}:00",
                end_time=f"{hour:02d}:30",
            ),
        )
        assert response.status_code == 201
    page = client.get("/api/lessons?limit=2&offset=0").json()
    assert page["total"] == 3
    assert len(page["items"]) == 2
    rest = client.get("/api/lessons?limit=2&offset=2").json()
    assert len(rest["items"]) == 1


def test_personal_marks_stay_private(client, bot_headers, as_user):
    client.post(
        "/api/users", headers=bot_headers, json={"telegram_chat_id": 11, "display_name": "Студент"}
    )
    client.post(
        "/api/users", headers=bot_headers, json={"telegram_chat_id": 12, "display_name": "Другой"}
    )
    created = client.post("/api/lessons", headers=bot_headers, json=lesson())
    lesson_id = created.json()["id"]
    author = as_user(11)
    other = as_user(12)

    note = client.post(
        f"/api/lessons/{lesson_id}/note", headers=author, json={"body": "моя тетрадь"}
    )
    assert note.status_code == 201
    duplicate = client.post(f"/api/lessons/{lesson_id}/note", headers=author, json={"body": "ещё"})
    assert duplicate.status_code == 409
    hidden = client.patch(f"/api/notes/{note.json()['id']}", headers=other, json={"body": "чужая"})
    assert hidden.status_code == 404
    assert "моя тетрадь" not in client.get(f"/api/lessons/{lesson_id}").text

    deadline = client.post(
        f"/api/lessons/{lesson_id}/deadline",
        headers=author,
        json={"body": "сдать лабораторную"},
    )
    assert deadline.status_code == 201
    patched = client.patch(
        f"/api/deadlines/{deadline.json()['id']}",
        headers=author,
        json={"body": "сдать до пары"},
    )
    assert patched.status_code == 200

    skip = client.post(f"/api/lessons/{lesson_id}/skip", headers=author)
    assert skip.status_code == 201
    assert client.post(f"/api/lessons/{lesson_id}/skip", headers=author).status_code == 409
    assert client.get("/api/lessons").json()["total"] == 1

    day = client.get(
        "/api/me/day",
        headers=author,
        params={"date": "2026-12-01", "at": "2026-12-01T08:00:00+03:00"},
    )
    assert day.status_code == 200
    body = day.json()
    assert body["items"][0]["skipped"] is True
    assert body["items"][0]["key"] in body["skipped_keys"]
    assert body["items"][0]["note"] == "моя тетрадь"
    assert body["nearest_deadline"]["text"] == "сдать до пары"
    other_day = client.get("/api/me/day?date=2026-12-01", headers=other).json()
    assert other_day["items"][0]["note"] is None
    assert other_day["skipped_keys"] == []

    assert client.delete(f"/api/notes/{note.json()['id']}", headers=author).status_code == 204
    assert (
        client.delete(f"/api/deadlines/{deadline.json()['id']}", headers=author).status_code == 204
    )
    assert client.delete(f"/api/lessons/{lesson_id}/skip", headers=author).status_code == 204


def test_my_lists_are_paginated(client, bot_headers, as_user):
    client.post(
        "/api/users", headers=bot_headers, json={"telegram_chat_id": 21, "display_name": "Студент"}
    )
    headers = as_user(21)
    for hour in (9, 10, 11):
        created = client.post(
            "/api/lessons",
            headers=bot_headers,
            json=lesson(
                subject=f"Пара {hour}", start_time=f"{hour:02d}:00", end_time=f"{hour:02d}:30"
            ),
        )
        lesson_id = created.json()["id"]
        assert (
            client.post(
                f"/api/lessons/{lesson_id}/deadline",
                headers=headers,
                json={"body": f"срок {hour}"},
            ).status_code
            == 201
        )
    page = client.get("/api/me/deadlines?limit=2&offset=0", headers=headers).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2
    renamed = client.patch("/api/me", headers=headers, json={"display_name": "Студент БПИ"})
    assert renamed.status_code == 200
    assert renamed.json()["display_name"] == "Студент БПИ"


def test_sync_is_one_transaction(client, bot_headers, monkeypatch):
    calls = {"count": 0}
    original = schedule_service._revision

    def fail_on_second(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("сбой записи")
        return original(*args, **kwargs)

    monkeypatch.setattr(schedule_service, "_revision", fail_on_second)
    first = lesson()
    second = lesson(subject="Базы данных", start_time="12:20", end_time="13:50")
    with pytest.raises(RuntimeError):
        client.post(
            "/api/schedule/sync",
            headers=bot_headers,
            json={
                "group_name": "БПИ2610",
                "start": "2026-12-01",
                "end": "2026-12-01",
                "lessons": [first, second],
            },
        )
    assert client.get("/api/lessons").json()["total"] == 0


def test_sync_updates_and_removes(client, bot_headers):
    payload = {
        "group_name": "БПИ2610",
        "start": "2026-12-01",
        "end": "2026-12-01",
        "lessons": [
            lesson(),
            lesson(subject="Базы данных", start_time="12:20", end_time="13:50"),
        ],
    }
    created = client.post("/api/schedule/sync", headers=bot_headers, json=payload)
    assert created.status_code == 200
    assert created.json()["created"] == 2
    payload["lessons"] = [lesson(rooms="А-12")]
    changed = client.post("/api/schedule/sync", headers=bot_headers, json=payload)
    assert changed.status_code == 200
    body = changed.json()
    assert body["updated"] == 1
    assert body["removed"] == 1
    assert {item["change_kind"] for item in body["revisions"]} == {"updated", "removed"}
    assert client.get("/api/lessons").json()["total"] == 1


def test_personal_list_does_not_query_each_lesson(client, bot_headers, as_user):
    client.post(
        "/api/users", headers=bot_headers, json={"telegram_chat_id": 31, "display_name": "Студент"}
    )
    headers = as_user(31)
    for hour in range(8, 14):
        created = client.post(
            "/api/lessons",
            headers=bot_headers,
            json=lesson(
                subject=f"Пара {hour}", start_time=f"{hour:02d}:00", end_time=f"{hour:02d}:40"
            ),
        )
        client.post(
            f"/api/lessons/{created.json()['id']}/note",
            headers=headers,
            json={"body": f"заметка {hour}"},
        )
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        del conn, cursor, parameters, context, executemany
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        response = client.get("/api/me/lessons?limit=20", headers=headers)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert response.status_code == 200
    assert response.json()["total"] == 6
    selects = [item for item in statements if item.lstrip().lower().startswith("select")]
    assert len(selects) <= 5


def test_indexes_exist():
    db = SessionLocal()
    rows = db.execute(
        text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' "
            "AND indexname IN ("
            "'ix_lessons_group_date', 'ix_revisions_lesson_changed', 'ix_deadlines_user', "
            "'ix_login_codes_user'"
            ")"
        )
    )
    names = {row[0] for row in rows}
    db.close()
    assert names == {
        "ix_lessons_group_date",
        "ix_revisions_lesson_changed",
        "ix_deadlines_user",
        "ix_login_codes_user",
    }


def test_login_code_works_once(client, bot_headers):
    created = client.post(
        "/api/users",
        headers=bot_headers,
        json={"telegram_chat_id": 1001, "display_name": "Ярослав"},
    )
    assert created.status_code == 201
    issued = client.post(
        "/api/me/login-code",
        headers={**bot_headers, "X-Telegram-Chat-Id": "1001"},
    )
    assert issued.status_code == 200
    code = issued.json()["code"]
    assert len(code) == 6
    page = client.post("/login/code", data={"code": code})
    assert page.status_code == 200
    assert "БПИ2610" in page.text
    again = client.post("/login/code", data={"code": code})
    assert again.status_code == 401
    fresh = client.post(
        "/api/me/login-code",
        headers={**bot_headers, "X-Telegram-Chat-Id": "1001"},
    )
    assert fresh.json()["code"] != code
