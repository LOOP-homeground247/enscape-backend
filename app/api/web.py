import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import read_bearer_token
from app.db.models import User, WebPerson
from app.db.session import get_db
from app.services.storage import read_upload
from app.web import service
from app.web.security import create_web_token, decode_web_token, public_web_user

router = APIRouter(prefix="/web", tags=["web"])


def read_filters(
    month: str | None = None,
    dept: str | None = None,
    region: str | None = None,
    status: str | None = None,
    slip: str | None = None,
    q: str | None = None,
    personId: str | None = None,
) -> dict[str, str | None]:
    return {
        "month": month,
        "dept": dept,
        "region": region,
        "status": status,
        "slip": slip,
        "q": q,
        "personId": personId,
    }


def issue_web_auth(response: Response, user: dict[str, Any]) -> dict[str, Any]:
    token = create_web_token(user)
    response.set_cookie(
        key=settings.WEB_AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.APP_ENV == "prod",
        path="/",
        max_age=settings.JWT_EXPIRES_SECONDS,
    )
    return {
        "token": token,
        "tokenType": "Bearer",
        "expiresIn": settings.JWT_EXPIRES_SECONDS,
        "user": user,
    }


async def get_web_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    header_token = read_bearer_token(request.headers.get("authorization"))
    cookie_token = request.cookies.get(settings.WEB_AUTH_COOKIE_NAME)
    candidates: list[str] = []
    if header_token:
        candidates.append(header_token)
    if cookie_token and cookie_token != header_token:
        candidates.append(cookie_token)
    if not candidates:
        raise ApiError(401, "UNAUTHORIZED", "로그인이 필요합니다.")

    for token in candidates:
        payload = decode_web_token(token)
        if not payload:
            continue
        user = public_web_user(payload)
        login_role = "admin" if user["admin"] else "employee"
        if user["id"] == settings.WEB_ADMIN_EMPLOYEE_ID or user["employeeId"] == settings.WEB_ADMIN_EMPLOYEE_ID:
            return service.with_login_role(service.admin_user(), login_role)
        app_user = await db.get(User, user["id"])
        if app_user:
            return service.with_login_role(service._app_user_public(app_user), login_role)
        person = await db.get(WebPerson, user["employeeId"])
        if person:
            return service.with_login_role(service._user_public(person), login_role)

    raise ApiError(401, "UNAUTHORIZED", "로그인이 필요합니다.")


async def get_optional_web_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any] | None:
    header_token = read_bearer_token(request.headers.get("authorization"))
    cookie_token = request.cookies.get(settings.WEB_AUTH_COOKIE_NAME)
    if not header_token and not cookie_token:
        return None
    try:
        return await get_web_user(request, db)
    except ApiError:
        return None


@router.post("/auth/login")
async def login(
    body: dict[str, Any],
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await service.login(
        db,
        str(body.get("username") or body.get("employeeId") or ""),
        str(body.get("password") or ""),
        str(body.get("role") or "employee"),
    )
    return issue_web_auth(response, result["user"])


@router.post("/auth/admin")
async def admin_login(body: dict[str, Any], response: Response) -> dict[str, Any]:
    result = service.verify_admin(
        str(body.get("username") or body.get("employeeId") or ""),
        str(body.get("key") or ""),
    )
    return issue_web_auth(response, result["user"])


@router.post("/auth/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(
        key=settings.WEB_AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.APP_ENV == "prod",
    )
    return {"ok": True}


@router.get("/me")
async def me(user: Annotated[dict[str, Any], Depends(get_web_user)]) -> dict[str, Any]:
    return user


@router.get("/catalog")
async def catalog(
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[dict[str, Any] | None, Depends(get_optional_web_user)],
) -> dict[str, Any]:
    return await service.catalog(db, user)


@router.get("/batch")
async def get_batch(
    _: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.batch_status(db)


@router.post("/batch")
async def post_batch(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.rerun_batch(db, user)


@router.get("/people")
async def people(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str | None = Query(default=None),
    dept: str | None = Query(default=None),
    region: str | None = Query(default=None),
    status: str | None = Query(default=None),
    slip: str | None = Query(default=None),
    q: str | None = Query(default=None),
    personId: str | None = Query(default=None),
) -> dict[str, Any]:
    return await service.list_people(db, user, read_filters(month, dept, region, status, slip, q, personId))


@router.get("/people/{person_id}")
async def person_detail(
    person_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str | None = Query(default=None),
    dept: str | None = Query(default=None),
    region: str | None = Query(default=None),
    status: str | None = Query(default=None),
    slip: str | None = Query(default=None),
    q: str | None = Query(default=None),
    personId: str | None = Query(default=None),
) -> dict[str, Any]:
    return await service.get_person(
        db, user, person_id, read_filters(month, dept, region, status, slip, q, personId)
    )


@router.get("/erp-rows")
async def erp_rows(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str | None = Query(default=None),
    dept: str | None = Query(default=None),
    region: str | None = Query(default=None),
    status: str | None = Query(default=None),
    slip: str | None = Query(default=None),
    q: str | None = Query(default=None),
    personId: str | None = Query(default=None),
) -> dict[str, Any]:
    return await service.list_erp_rows(db, user, read_filters(month, dept, region, status, slip, q, personId))


@router.get("/receipts")
async def receipts(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str | None = Query(default=None),
    dept: str | None = Query(default=None),
    region: str | None = Query(default=None),
    status: str | None = Query(default=None),
    slip: str | None = Query(default=None),
    q: str | None = Query(default=None),
    personId: str | None = Query(default=None),
) -> dict[str, Any]:
    return await service.list_receipts(db, user, read_filters(month, dept, region, status, slip, q, personId))


@router.post("/receipts/approve-bulk")
async def approve_bulk(
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    ids = body.get("ids") if isinstance(body.get("ids"), list) else []
    return await service.approve_bulk(db, user, [str(item) for item in ids], bool(body.get("confirmed")))


@router.get("/uploads/{file_path:path}")
async def uploaded_file(
    file_path: str,
    _: Annotated[dict[str, Any], Depends(get_web_user)],
) -> FileResponse:
    target = (settings.UPLOAD_DIR / file_path).resolve()
    root = settings.UPLOAD_DIR.resolve()
    if root not in target.parents and target != root:
        raise ApiError(404, "NOT_FOUND", "파일을 찾을 수 없습니다.")
    if not target.is_file():
        raise ApiError(404, "NOT_FOUND", "파일을 찾을 수 없습니다.")
    return FileResponse(target)


@router.get("/receipts/{receipt_id}")
async def receipt_detail(
    receipt_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str | None = Query(default=None),
    dept: str | None = Query(default=None),
    region: str | None = Query(default=None),
    status: str | None = Query(default=None),
    slip: str | None = Query(default=None),
    q: str | None = Query(default=None),
    personId: str | None = Query(default=None),
) -> dict[str, Any]:
    return await service.get_receipt(
        db, user, receipt_id, read_filters(month, dept, region, status, slip, q, personId)
    )


@router.patch("/receipts/{receipt_id}")
async def patch_receipt(
    receipt_id: str,
    request: Request,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        raw = form.get("payload") or form.get("body")
        if not isinstance(raw, str):
            # multipart fields
            body = {
                "target": form.get("target"),
                "reason": form.get("reason"),
                "values": json.loads(str(form.get("values") or "{}")),
                "evidenceRequired": form.get("evidenceRequired"),
            }
        else:
            try:
                body = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ApiError(400, "VALIDATION_ERROR", "요청 본문을 읽을 수 없습니다.") from exc
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise ApiError(400, "VALIDATION_ERROR", "요청 본문을 읽을 수 없습니다.") from exc
    evidence_required = body.get("evidenceRequired")
    if isinstance(evidence_required, str):
        evidence_required = evidence_required.lower() in {"1", "true", "yes"}
    return await service.patch_receipt(
        db,
        user,
        receipt_id,
        str(body.get("target") or ""),
        str(body.get("reason") or ""),
        body.get("values") if isinstance(body.get("values"), dict) else {},
        evidence_required if isinstance(evidence_required, bool) else None,
    )


@router.post("/receipts/{receipt_id}/approve")
async def approve_receipt(
    receipt_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.approve_receipt(
        db, user, receipt_id, bool(body.get("confirmed")), str(body.get("reason") or "")
    )


@router.post("/receipts/{receipt_id}/request-edit")
async def request_edit(
    receipt_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.request_edit(db, user, receipt_id, str(body.get("message") or ""))


@router.post("/receipts/{receipt_id}/resubmit")
async def resubmit_receipt(
    receipt_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    payload: Annotated[str, Form()],
    evidence: Annotated[list[UploadFile], File()] = [],
) -> dict[str, Any]:
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "VALIDATION_ERROR", "제출 본문을 읽을 수 없습니다.") from exc
    files: list[tuple[str, str, bytes]] = []
    for item in evidence or []:
        data, content_type, filename = await read_upload(item, images_only=False)
        files.append((filename, content_type, data))
    return await service.resubmit_receipt(db, user, receipt_id, body, files)
