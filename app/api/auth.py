import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import create_access_token, hash_password, verify_password
from app.data.catalog import DEPARTMENT_NAMES
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import (
    DEFAULT_ROLE,
    USERNAME_PATTERN,
    AuthSuccess,
    AuthUser,
    LoginRequest,
    LogoutResponse,
    SignupRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])

USERNAME_RE = re.compile(USERNAME_PATTERN)


def normalize_text(value: str) -> str:
    return value.strip()


def normalize_username(value: str) -> str:
    return value.strip().lower()


def validate_signup(body: SignupRequest) -> tuple[str, str, str, str]:
    department = normalize_text(body.department)
    name = normalize_text(body.name)
    username = normalize_username(body.username)
    password = body.password if isinstance(body.password, str) else ""

    if not department:
        raise ApiError(400, "VALIDATION_ERROR", "부서를 입력해 주세요.")
    if department not in DEPARTMENT_NAMES:
        raise ApiError(400, "VALIDATION_ERROR", "부서를 목록에서 선택해 주세요.")
    if not name:
        raise ApiError(400, "VALIDATION_ERROR", "이름을 입력해 주세요.")
    if not USERNAME_RE.fullmatch(username):
        raise ApiError(400, "VALIDATION_ERROR", "아이디는 영문 소문자, 숫자, _ 로 3~20자여야 합니다.")
    if len(password) < 8:
        raise ApiError(400, "VALIDATION_ERROR", "비밀번호는 8자 이상이어야 합니다.")
    return department, name, username, password


def validate_login(body: LoginRequest) -> tuple[str, str]:
    username = normalize_username(body.username)
    password = body.password if isinstance(body.password, str) else ""
    if not username or not password:
        raise ApiError(400, "VALIDATION_ERROR", "아이디와 비밀번호를 입력해 주세요.")
    return username, password


def public_user(user: User) -> AuthUser:
    return AuthUser(
        id=user.id,
        username=user.username,
        name=user.name,
        role=user.role,
        department=user.department,
    )


def issue_auth_response(response: Response, user: User, status_code: int) -> AuthSuccess:
    token = create_access_token(
        {
            "id": user.id,
            "username": user.username,
            "name": user.name,
            "department": user.department,
            "role": user.role,
        }
    )
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.APP_ENV == "prod",
        path="/",
        max_age=settings.JWT_EXPIRES_SECONDS,
    )
    response.status_code = status_code
    return AuthSuccess(
        token=token,
        tokenType="Bearer",
        expiresIn=settings.JWT_EXPIRES_SECONDS,
        user=public_user(user),
    )


@router.post("/signup", response_model=AuthSuccess, status_code=201)
async def signup(
    body: SignupRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthSuccess:
    department, name, username, password = validate_signup(body)
    existing = await db.scalar(select(User).where(User.username == username))
    if existing:
        raise ApiError(409, "CONFLICT", "이미 사용 중인 아이디입니다.")

    user = User(
        id=f"usr_{uuid.uuid4().hex[:8]}",
        username=username,
        name=name,
        department=department,
        role=DEFAULT_ROLE,
        password_hash=hash_password(password),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ApiError(409, "CONFLICT", "이미 사용 중인 아이디입니다.") from exc
    await db.refresh(user)
    return issue_auth_response(response, user, 201)


@router.post("/login", response_model=AuthSuccess)
async def login(
    body: LoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthSuccess:
    username, password = validate_login(body)
    user = await db.scalar(select(User).where(User.username == username))
    if not user or not verify_password(password, user.password_hash):
        raise ApiError(401, "UNAUTHORIZED", "아이디 또는 비밀번호가 올바르지 않습니다.")
    return issue_auth_response(response, user, 200)


@router.post("/logout", response_model=LogoutResponse)
async def logout(response: Response) -> LogoutResponse:
    response.delete_cookie(
        key=settings.AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.APP_ENV == "prod",
    )
    return LogoutResponse(ok=True)
