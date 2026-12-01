import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User

Db = Annotated[Session, Depends(get_db)]


def require_bot(x_api_key: Annotated[str | None, Header()] = None) -> None:
    expected = get_settings().bot_api_key
    if x_api_key is None or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Нужен ключ бота")


def current_user(
    request: Request,
    db: Db,
    x_api_key: Annotated[str | None, Header()] = None,
    x_telegram_chat_id: Annotated[int | None, Header()] = None,
) -> User | None:
    user_id = request.session.get("user_id")
    if user_id:
        user = db.get(User, int(user_id))
        if user is not None:
            return user
    expected = get_settings().bot_api_key
    if x_api_key is None or x_telegram_chat_id is None:
        return None
    if not secrets.compare_digest(x_api_key, expected):
        return None
    return db.scalar(select(User).where(User.telegram_chat_id == x_telegram_chat_id))


def require_user(user: Annotated[User | None, Depends(current_user)]) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Нужно войти")
    return user


Viewer = Annotated[User, Depends(require_user)]
OptionalUser = Annotated[User | None, Depends(current_user)]
Bot = Annotated[None, Depends(require_bot)]
