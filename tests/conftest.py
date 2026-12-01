import os
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]


def _database_url() -> str:
    raw = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://schedule:schedule@localhost:5432/schedule_test",
    )
    base, _, dbname = raw.rpartition("/")
    query = ""
    if "?" in dbname:
        dbname, query = dbname.split("?", 1)
        query = "?" + query
    if not dbname.endswith("_test"):
        dbname = "schedule_test"
    url = f"{base}/{dbname}{query}"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "test-secret")
    os.environ.setdefault("BOT_API_KEY", "test-bot-key")
    os.environ.setdefault("PUBLIC_BASE_URL", "http://testserver")
    os.environ.setdefault("GROUP_NAME", "БПИ2610")
    return url


TEST_URL = _database_url()


def _ensure_database() -> None:
    admin = TEST_URL.replace("postgresql+psycopg://", "postgresql://")
    admin = admin.rpartition("/")[0] + "/postgres"
    with psycopg.connect(admin, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s",
            ("schedule_test",),
        ).fetchone()
        if exists is None:
            connection.execute("CREATE DATABASE schedule_test")


@pytest.fixture(scope="session", autouse=True)
def migrated() -> None:
    _ensure_database()
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    from app.db import SessionLocal

    db = SessionLocal()
    db.execute(
        text(
            "TRUNCATE TABLE lesson_revisions, lesson_notes, lesson_deadlines, "
            "lesson_skips, login_codes, lessons, users RESTART IDENTITY CASCADE"
        )
    )
    db.commit()
    db.close()


@pytest.fixture
def client():
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def bot_headers() -> dict[str, str]:
    return {"X-Api-Key": os.environ["BOT_API_KEY"]}


@pytest.fixture
def as_user(bot_headers):
    def headers(chat_id: int) -> dict[str, str]:
        return {**bot_headers, "X-Telegram-Chat-Id": str(chat_id)}

    return headers
