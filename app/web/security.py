from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.core.config import settings
from app.core.security import JWT_ALGORITHM


def create_web_token(user: dict[str, Any]) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": user["id"],
        "employeeId": user["employeeId"],
        "name": user["name"],
        "department": user["department"],
        "role": user["role"],
        "admin": bool(user["admin"]),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=settings.JWT_EXPIRES_SECONDS)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_web_token(token: str) -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    if not payload.get("sub") or not payload.get("employeeId"):
        return None
    return payload


def public_web_user(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": payload["sub"],
        "employeeId": payload["employeeId"],
        "name": payload["name"],
        "department": payload["department"],
        "role": payload["role"],
        "admin": bool(payload.get("admin")),
    }
