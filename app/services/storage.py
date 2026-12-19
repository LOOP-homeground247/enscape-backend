import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.core.errors import ApiError

IMAGE_PREFIX = "image/"
EVIDENCE_TYPES = {"application/pdf"}


async def read_upload(file: UploadFile, *, images_only: bool) -> tuple[bytes, str, str]:
    content_type = (file.content_type or "").lower()
    filename = file.filename or "upload"
    if images_only:
        if not content_type.startswith(IMAGE_PREFIX):
            raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "영수증은 이미지 파일만 올릴 수 있습니다.")
    elif not (content_type.startswith(IMAGE_PREFIX) or content_type in EVIDENCE_TYPES):
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "추가 증빙은 이미지 또는 PDF만 올릴 수 있습니다.")

    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE", "파일 용량이 너무 큽니다.")
    if not data:
        raise ApiError(400, "VALIDATION_ERROR", "빈 파일은 올릴 수 없습니다.")
    return data, content_type, filename


def save_bytes(user_id: str, receipt_id: str, kind: str, filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower() or ".bin"
    folder = settings.UPLOAD_DIR / user_id / receipt_id
    folder.mkdir(parents=True, exist_ok=True)
    stored = folder / f"{kind}_{uuid.uuid4().hex[:8]}{suffix}"
    stored.write_bytes(data)
    return str(stored.relative_to(settings.UPLOAD_DIR)).replace("\\", "/")
