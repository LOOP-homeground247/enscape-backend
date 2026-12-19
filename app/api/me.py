from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user, to_auth_user
from app.db.models import User
from app.schemas.auth import AuthUser

router = APIRouter(tags=["me"])


@router.get("/me", response_model=AuthUser)
async def me(user: Annotated[User, Depends(get_current_user)]) -> AuthUser:
    return to_auth_user(user)
