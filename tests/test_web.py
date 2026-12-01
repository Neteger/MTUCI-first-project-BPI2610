def test_site_login_note_and_revision(client, bot_headers):
    created = client.post(
        "/api/lessons",
        headers=bot_headers,
        json={
            "group_name": "БПИ2610",
            "lesson_date": "2026-12-01",
            "start_time": "09:00",
            "end_time": "10:30",
            "subject": "Программирование",
            "kind": "Практическое занятие",
            "rooms": "Н-201",
            "teachers": "Преподаватель",
            "weekday": "Вторник",
        },
    )
    lesson_id = created.json()["id"]
    client.patch(f"/api/lessons/{lesson_id}", headers=bot_headers, json={"rooms": "Н-301"})
    revision_id = client.get(f"/api/lessons/{lesson_id}/revisions").json()["items"][0]["id"]

    login = client.post(
        "/login", data={"telegram_chat_id": "1001", "pin": "1234", "display_name": "Ярослав"}
    )
    assert login.status_code == 200
    assert "БПИ2610" in login.text

    saved = client.post(f"/lessons/{lesson_id}/note", data={"body": "взять ноутбук"})
    assert saved.status_code == 200
    assert "взять ноутбук" in saved.text
    assert "Через 20 минут: 09:00 Программирование" in saved.text
    assert "Заметка: взять ноутбук" in saved.text
    client.post(f"/lessons/{lesson_id}/deadline", data={"body": "сдать лабораторную"})
    client.post(f"/lessons/{lesson_id}/skip")
    me = client.get("/me")
    assert "взять ноутбук" in me.text
    assert "сдать лабораторную" in me.text

    revision = client.get(f"/revisions/{revision_id}")
    assert revision.status_code == 200
    assert "Было" in revision.text
    assert "Н-201" in revision.text
    assert "взять ноутбук" not in revision.text

    week = client.get("/?day=2026-12-01")
    assert "Программирование" in week.text
    assert "не иду" in week.text


def test_week_names_a_long_gap_and_the_nearest_deadline(client, bot_headers, as_user):
    from datetime import date, timedelta

    day = date.today() + timedelta(days=20)

    def pair(subject: str, start: str, end: str) -> dict:
        return {
            "group_name": "БПИ2610",
            "lesson_date": day.isoformat(),
            "start_time": start,
            "end_time": end,
            "subject": subject,
            "kind": "Лекция",
            "rooms": "Н-301",
            "teachers": "Преподаватель",
            "weekday": "Понедельник",
        }

    client.post(
        "/api/lessons",
        headers=bot_headers,
        json=pair("Программирование", "09:00", "10:30"),
    )
    later = client.post(
        "/api/lessons",
        headers=bot_headers,
        json=pair("Базы данных", "12:20", "13:50"),
    )
    guest = client.get(f"/?day={day.isoformat()}")
    assert "Между 10:30 и 12:20 окно больше одной пары." in guest.text
    assert "Ближайший срок" not in guest.text

    client.post(
        "/api/users", headers=bot_headers, json={"telegram_chat_id": 77, "display_name": "Студент"}
    )
    author = as_user(77)
    assert (
        client.post(
            f"/api/lessons/{later.json()['id']}/deadline",
            headers=author,
            json={"body": "сдать отчёт"},
        ).status_code
        == 201
    )
    login = client.post("/login", data={"telegram_chat_id": "77", "pin": "1234"})
    assert login.status_code == 200
    page = client.get(f"/?day={day.isoformat()}")
    assert "окно больше одной пары" in page.text
    assert "Ближайший срок:" in page.text
    assert "сдать отчёт" in page.text

    calendar = client.get(f"/calendar.ics?day={day.isoformat()}")
    assert calendar.status_code == 200
    assert "text/calendar" in calendar.headers["content-type"]
    assert "Программирование" in calendar.text
    assert "DTSTART;TZID=Europe/Moscow" in calendar.text

    search = client.get("/search", params={"q": "Базы"})
    assert search.status_code == 200
    assert "Базы данных" in search.text
    assert "Программирование" not in search.text
