from typing import Literal

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

ErrorCode = Literal[
    "VALIDATION_ERROR",
    "UNAUTHORIZED",
    "FORBIDDEN",
    "NOT_FOUND",
    "CONFLICT",
    "FILE_TOO_LARGE",
    "UNSUPPORTED_MEDIA_TYPE",
    "OCR_UNAVAILABLE",
]

STATUS_CODES: dict[int, ErrorCode] = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    413: "FILE_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    503: "OCR_UNAVAILABLE",
}


class ApiError(Exception):
    def __init__(self, status_code: int, code: ErrorCode, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def error_body(code: str, message: str) -> dict[str, dict[str, str]]:
    return {"error": {"code": code, "message": message}}


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_body(code, message))


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message)


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else None
    message = "요청 값이 올바르지 않습니다."
    if first:
        error_type = str(first.get("type", ""))
        if error_type in {"json_invalid", "json_type"}:
            message = "요청 본문을 읽을 수 없습니다."
        else:
            loc = ".".join(str(part) for part in first.get("loc", []) if part != "body")
            detail = str(first.get("msg", "")).strip()
            if loc and detail:
                message = f"{loc}: {detail}"
            elif detail:
                message = detail
    return error_response(400, "VALIDATION_ERROR", message)


async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = STATUS_CODES.get(exc.status_code, "VALIDATION_ERROR")
    message = exc.detail if isinstance(exc.detail, str) else "요청을 처리하지 못했습니다."
    return error_response(exc.status_code, code, message)
