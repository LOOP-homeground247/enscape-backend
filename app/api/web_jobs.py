from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.web import get_web_user
from app.core.errors import ApiError
from app.db.session import get_db
from app.verify import service

router = APIRouter(prefix="/web", tags=["web-jobs"])


@router.get("/jobs/catalog")
async def jobs_catalog(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    service.require_admin(user)
    return await service.jobs_catalog(db)


@router.get("/jobs/preview")
async def preview_job(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str = Query(...),
    dept: str | None = Query(default=None),
) -> dict[str, Any]:
    service.require_admin(user)
    return await service.preview_receipts(db, month, dept or "전체 부서")


@router.get("/jobs")
async def list_jobs(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(default=1),
    size: int = Query(default=20),
) -> dict[str, Any]:
    return await service.list_jobs(db, user, page, size)


@router.post("/jobs")
async def create_job(
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    name: Annotated[str, Form()],
    month: Annotated[str, Form()],
    dept: Annotated[str, Form()] = "전체 부서",
    sample: Annotated[bool, Form()] = False,
    file: Annotated[UploadFile | None, File()] = None,
) -> dict[str, Any]:
    file_bytes = None
    filename = None
    if file is not None and file.filename:
        filename = file.filename
        file_bytes = await file.read()
        if not file_bytes:
            raise ApiError(400, "VALIDATION_ERROR", "빈 파일은 올릴 수 없습니다.")
    return await service.create_job(
        db,
        user,
        name=name,
        month=month,
        department=dept,
        sample=sample,
        file_bytes=file_bytes,
        filename=filename,
    )


@router.get("/jobs/{job_id}")
async def get_job(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.get_job(db, user, job_id)


@router.post("/jobs/{job_id}/rerun")
async def rerun_job(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.rerun_job(db, user, job_id)


@router.get("/jobs/{job_id}/progress")
async def job_progress(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    payload = await service.get_job(db, user, job_id)
    return {
        "id": payload["id"],
        "state": payload["state"],
        "progress": payload["progress"],
        "progressLabel": payload["progressLabel"],
        "failReason": payload["failReason"],
        "files": payload.get("files") or [],
    }


@router.get("/jobs/{job_id}/dashboard")
async def job_dashboard(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    dept: str | None = Query(default=None),
) -> dict[str, Any]:
    return await service.dashboard(db, user, job_id, dept)


@router.get("/jobs/{job_id}/transactions")
async def job_transactions(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    view: str = Query(default="verify"),
    dept: str | None = Query(default=None),
    filter: str | None = Query(default=None),
    q: str | None = Query(default=None),
    page: int = Query(default=1),
    size: int = Query(default=10),
    cursor: str | None = Query(default=None),
) -> dict[str, Any]:
    return await service.list_transactions(
        db,
        user,
        job_id,
        view=view,
        department=dept,
        filt=filter,
        query=q,
        page=page,
        size=size,
        cursor=cursor,
    )


@router.get("/jobs/{job_id}/transactions/{tx_id}")
async def job_transaction(
    job_id: str,
    tx_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.get_transaction(db, user, job_id, tx_id)


@router.patch("/jobs/{job_id}/transactions/{tx_id}")
async def patch_transaction(
    job_id: str,
    tx_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.patch_transaction(
        db,
        user,
        job_id,
        tx_id,
        str(body.get("target") or ""),
        str(body.get("reason") or ""),
        body.get("values") if isinstance(body.get("values"), dict) else {},
    )


@router.post("/jobs/{job_id}/transactions/{tx_id}/apply-recommended")
async def apply_recommended(
    job_id: str,
    tx_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.apply_recommended(db, user, job_id, tx_id, str(body.get("reason") or "권장값 반영"))


@router.post("/jobs/{job_id}/transactions/{tx_id}/approve")
async def approve_transaction(
    job_id: str,
    tx_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.approve_transaction(
        db, user, job_id, tx_id, bool(body.get("confirmed")), str(body.get("reason") or "")
    )


@router.post("/jobs/{job_id}/transactions/approve-bulk")
async def approve_bulk(
    job_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    ids = body.get("ids") if isinstance(body.get("ids"), list) else []
    return await service.approve_bulk(db, user, job_id, [str(item) for item in ids], bool(body.get("confirmed")))


@router.post("/jobs/{job_id}/transactions/{tx_id}/request-edit")
async def request_edit(
    job_id: str,
    tx_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.request_edit(db, user, job_id, tx_id, str(body.get("message") or ""))


@router.post("/jobs/{job_id}/transactions/{tx_id}/link")
async def link_transaction(
    job_id: str,
    tx_id: str,
    body: dict[str, Any],
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await service.link_transaction(
        db, user, job_id, tx_id, str(body.get("rowKey") or ""), str(body.get("reason") or "")
    )


@router.get("/jobs/{job_id}/export")
async def export_job(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_web_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    csv_text = await service.export_job(db, user, job_id)
    return Response(
        content="\ufeff" + csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="yeongsujjak.csv"'},
    )
