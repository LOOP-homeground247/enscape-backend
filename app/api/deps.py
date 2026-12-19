from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import decode_access_token, read_bearer_token
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import AuthUser


def to_auth_user(user: User) -> AuthUser:
    return AuthUser(
        id=user.id,
        username=user.username,
        name=user.name,
        role=user.role,
        department=user.department,
    )


async def get_current_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    header_token = read_bearer_token(request.headers.get("authorization"))
    cookie_token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    candidates: list[str] = []
    if header_token:
        candidates.append(header_token)
    if cookie_token and cookie_token != header_token:
        candidates.append(cookie_token)
    if not candidates:
        raise ApiError(401, "UNAUTHORIZED", "로그인이 필요합니다.")

    for token in candidates:
        payload = decode_access_token(token)
        if not payload:
            continue
        user = await db.scalar(select(User).where(User.id == payload["sub"]))
        if user:
            return user

    raise ApiError(401, "UNAUTHORIZED", "로그인이 필요합니다.")
