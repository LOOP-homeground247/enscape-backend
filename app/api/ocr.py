from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.db.models import User
from app.ocr.models import list_models

router = APIRouter(prefix="/ocr", tags=["ocr"])


@router.get("/models")
async def get_ocr_models(_: Annotated[User, Depends(get_current_user)]) -> dict:
    return {"items": list_models()}
