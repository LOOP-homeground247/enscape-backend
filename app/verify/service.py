from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ApiError
from app.db.models import (
    Receipt,
    VerifyAction,
    VerifyErpRow,
    VerifyFieldResult,
    VerifyJob,
    VerifyJobEvidence,
    VerifyJobFile,
    VerifyRun,
    VerifyTransaction,
    WebErpRow,
    WebMeta,
    WebReceipt,
)
from app.verify.bundle import bundle_payments
from app.verify.evidence import catalog_scope, list_submitted_evidence
from app.verify.judge import judge_match
from app.verify.match import match_transactions
from app.verify.normalize import FIVE_FIELDS, as_money, month_of
from app.verify.parse_erp import parse_erp_rows, rows_from_seed
from app.web.mobile_view import employee_values, fill_missing, five_values, ocr_values, submitted_values
from app.verify.xlsx import XlsxError
from app.web.rules import now_label

ALL_DEPT = {"", "전체", "전체 부서", None}


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def require_admin(user: dict[str, Any]) -> None:
    if not user.get("admin"):
        raise ApiError(403, "FORBIDDEN", "관리자만 호출할 수 있습니다.")


def scope_label(month: str, department: str) -> str:
    month_label = "전체 월" if month in {"전체", ""} else month
    dept_label = "전체 부서" if department in ALL_DEPT else department
    if month in {"전체", ""} and department in ALL_DEPT:
        return "전체"
    return f"{month_label} {dept_label}".strip()


def job_public(job: VerifyJob, counts: dict[str, int] | None = None) -> dict[str, Any]:
    return {
        "id": job.id,
        "name": job.name,
        "month": job.month,
        "dept": job.department,
        "scope": scope_label(job.month, job.department),
        "state": job.state,
        "failReason": job.fail_reason or "",
        "progress": job.progress,
        "progressLabel": job.progress_label,
        "receiptCount": job.receipt_count,
        "slipCount": job.slip_count,
        "transactionCount": job.transaction_count,
        "statusCounts": counts
        or {"검증 대기": 0, "확인 필요": 0, "검증 완료": 0},
        "createdAt": job.created_at.isoformat() if job.created_at else None,
        "runId": job.current_run_id,
    }


async def status_counts(db: AsyncSession, job: VerifyJob) -> dict[str, int]:
    counts = {"검증 대기": 0, "확인 필요": 0, "검증 완료": 0}
    if not job.current_run_id:
        return counts
    rows = (
        await db.execute(
            select(VerifyTransaction.status, func.count())
            .where(VerifyTransaction.job_id == job.id, VerifyTransaction.run_id == job.current_run_id)
            .group_by(VerifyTransaction.status)
        )
    ).all()
    for status, count in rows:
        counts[status] = int(count)
    return counts


async def require_job(db: AsyncSession, job_id: str) -> VerifyJob:
    job = await db.get(VerifyJob, job_id)
    if not job:
        raise ApiError(404, "NOT_FOUND", "검증 작업을 찾을 수 없습니다.")
    return job


async def preview_receipts(db: AsyncSession, month: str, department: str) -> dict[str, Any]:
    try:
        items = await list_submitted_evidence(db, month, department)
    except Exception as exc:
        raise ApiError(500, "VALIDATION_ERROR", "서버 증빙을 조회하지 못했습니다.") from exc
    return {
        "month": month,
        "dept": department or "전체 부서",
        "receiptCount": len(items),
        "empty": len(items) == 0,
        "failed": False,
    }


def _save_upload(job_id: str, filename: str, data: bytes) -> str:
    folder = settings.UPLOAD_DIR / "verify" / job_id
    folder.mkdir(parents=True, exist_ok=True)
    suffix = ".xlsx" if filename.lower().endswith(".xlsx") else ".bin"
    stored = folder / f"erp_{uuid.uuid4().hex[:8]}{suffix}"
    stored.write_bytes(data)
    return str(stored.relative_to(settings.UPLOAD_DIR)).replace("\\", "/")


async def _seed_erp_rows(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.scalars(select(WebErpRow).where(WebErpRow.kind == "original").order_by(WebErpRow.id))
    ).all()
    if rows:
        return rows_from_seed([list(row.values) for row in rows])
    meta = await db.get(WebMeta, 1)
    if meta is None:
        return []
    return []


async def _previous_reviews(db: AsyncSession, job: VerifyJob) -> dict[str, VerifyTransaction]:
    if not job.current_run_id:
        return {}
    rows = (
        await db.scalars(
            select(VerifyTransaction).where(
                VerifyTransaction.job_id == job.id,
                VerifyTransaction.run_id == job.current_run_id,
            )
        )
    ).all()
    mapped: dict[str, VerifyTransaction] = {}
    for row in rows:
        key = row.receipt_id or row.display_key
        mapped[key] = row
    return mapped


def _values_changed(previous: VerifyTransaction, judged: dict[str, Any]) -> bool:
    return previous.receipt_values != judged["receipt_values"] or previous.erp_values != judged["erp_values"]


async def process_job(
    db: AsyncSession,
    job: VerifyJob,
    *,
    sample: bool,
    file_bytes: bytes | None,
    filename: str | None,
) -> VerifyJob:
    previous = await _previous_reviews(db, job)
    run = VerifyRun(id=new_id("run"), job_id=job.id, version=1, state="분석 중")
    last_version = await db.scalar(select(func.max(VerifyRun.version)).where(VerifyRun.job_id == job.id))
    run.version = int(last_version or 0) + 1
    db.add(run)
    job.state = "분석 중"
    job.progress = 10
    job.progress_label = "전표 파싱"
    job.fail_reason = ""
    await db.flush()

    file_row = VerifyJobFile(
        id=new_id("file"),
        job_id=job.id,
        run_id=run.id,
        kind="sample" if sample else "erp_xlsx",
        filename=filename or ("sample.xlsx" if sample else ""),
        state="처리 중",
    )
    db.add(file_row)

    try:
        if sample:
            parsed_rows = await _seed_erp_rows(db)
            if not parsed_rows:
                raise ValueError("샘플 전표를 불러오지 못했습니다.")
        else:
            if not file_bytes:
                raise ValueError("ERP 전표 엑셀을 확인하세요.")
            file_row.path = _save_upload(job.id, filename or "erp.xlsx", file_bytes)
            _, parsed_rows = parse_erp_rows(file_bytes)
        if job.month not in {"전체", ""}:
            parsed_rows = [
                row
                for row in parsed_rows
                if month_of(row.get("paid_on")) == job.month or str(row.get("slip_no") or "").startswith(job.month.replace("-", ""))
            ]
        if not parsed_rows:
            raise ValueError("선택한 범위에 해당하는 전표 행이 없습니다.")
        file_row.state = "완료"
    except (XlsxError, ValueError) as exc:
        file_row.state = "실패"
        file_row.fail_reason = str(exc)
        run.state = "실패"
        run.fail_reason = str(exc)
        run.finished_at = datetime.now(UTC)
        job.state = "실패"
        job.fail_reason = str(exc)
        job.progress = 0
        job.progress_label = "실패"
        await db.commit()
        await db.refresh(job)
        return job

    job.progress = 35
    job.progress_label = "서버 증빙 조회"
    evidence_items = await list_submitted_evidence(db, job.month, job.department)
    if not evidence_items:
        file_row.state = "실패"
        file_row.fail_reason = "해당 범위에 제출된 영수증이 없습니다."
        run.state = "실패"
        run.fail_reason = file_row.fail_reason
        run.finished_at = datetime.now(UTC)
        job.state = "실패"
        job.fail_reason = file_row.fail_reason
        job.progress_label = "실패"
        await db.commit()
        await db.refresh(job)
        return job

    existing_pins = {
        item.receipt_id: item
        for item in (
            await db.scalars(select(VerifyJobEvidence).where(VerifyJobEvidence.job_id == job.id))
        ).all()
    }
    for item in evidence_items:
        pin = existing_pins.get(item["receipt_id"])
        if pin is None:
            db.add(
                VerifyJobEvidence(
                    job_id=job.id,
                    receipt_id=item["receipt_id"],
                    source=item["source"],
                    receipt_version=item["receipt_version"],
                    department=item["department"],
                    employee_id=item["employee_id"],
                    employee_name=item["employee_name"],
                    image_url=item.get("image_url"),
                    ocr_values=item["ocr_values"],
                    submitted_values=item["submitted_values"],
                    slip_no=item.get("slip_no"),
                    currency=item.get("currency") or "KRW",
                )
            )
        else:
            item["receipt_version"] = pin.receipt_version
            item["ocr_values"] = pin.ocr_values
            item["submitted_values"] = pin.submitted_values
            item["values"] = fill_missing(five_values(pin.submitted_values), five_values(pin.ocr_values))
            item["employee"] = pin.submitted_values

    for row in parsed_rows:
        db.add(
            VerifyErpRow(
                job_id=job.id,
                run_id=run.id,
                file_id=file_row.id,
                excel_row=row["excel_row"],
                slip_no=row["slip_no"],
                row_key=row["row_key"],
                poster=row["poster"],
                emp_no=row["emp_no"],
                dept=row["dept"],
                account=row["account"],
                p_value=None if row.get("p_value") is None else str(row.get("p_value")),
                debit=row.get("debit"),
                credit=row.get("credit"),
                desc_v=row.get("desc_v"),
                shop=row.get("shop"),
                biz=row.get("biz"),
                paid_on=row.get("paid_on"),
                extra_ab=row.get("extra_ab"),
                currency=row.get("currency"),
                row_kind=row["row_kind"],
                raw_values=row["raw_values"],
            )
        )

    job.progress = 60
    job.progress_label = "거래 연결"
    bundles = bundle_payments(parsed_rows)
    matches = match_transactions(evidence_items, bundles)

    job.progress = 80
    job.progress_label = "항목 비교"
    tx_count = 0
    for index, match in enumerate(matches, start=1):
        judged = judge_match(match)
        evidence = match.get("evidence") or {}
        bundle = match.get("bundle") or {}
        receipt_id = evidence.get("receipt_id")
        display_key = receipt_id or bundle.get("row_key") or f"{job.id}-{index}"
        previous_row = previous.get(receipt_id or display_key)
        status = judged["status"]
        requested = False
        if previous_row and previous_row.status == "검증 완료" and not _values_changed(previous_row, judged):
            status = "검증 완료"
            requested = previous_row.requested
        elif previous_row and previous_row.requested:
            status = "확인 필요"
            requested = True
        tx_id = new_id("tx")
        tx = VerifyTransaction(
            id=tx_id,
            job_id=job.id,
            run_id=run.id,
            receipt_id=receipt_id,
            display_key=display_key,
            slip_no=bundle.get("slip_no") or evidence.get("slip_no") or "",
            department=evidence.get("department") or bundle.get("dept") or "",
            employee_id=evidence.get("employee_id") or bundle.get("emp_no") or "",
            employee_name=evidence.get("employee_name") or "",
            image_url=evidence.get("image_url"),
            judgment=judged["judgment"],
            status=status,
            reason=judged["reason"],
            unmatched=bool(match.get("unmatched") or evidence == {} or not match.get("bundle") and not match.get("duplicate")),
            duplicate=bool(match.get("duplicate")),
            requested=requested,
            receipt_values=judged["receipt_values"],
            erp_values=judged["erp_values"],
            ocr_values=evidence.get("ocr_values") or {},
            submitted_values=evidence.get("submitted_values") or {},
            erp_rows=[
                {
                    "id": row.get("row_key"),
                    "account": row.get("account"),
                    "debit": row.get("debit"),
                    "shop": row.get("shop"),
                    "m2": row.get("supply") if row.get("row_kind") == "vat" else row.get("p_value"),
                    "m3": row.get("paid_on"),
                }
                for row in (bundle.get("rows") or [])
            ],
            candidates=match.get("candidates") or [],
            receipt_version=int(evidence.get("receipt_version") or 1),
            sort_key=f"{bundle.get('slip_no') or ''}{display_key}",
        )
        db.add(tx)
        await db.flush()
        for field in judged["fields"]:
            db.add(
                VerifyFieldResult(
                    transaction_id=tx_id,
                    field=field["field"],
                    receipt_value=None if field["receiptValue"] is None else str(field["receiptValue"]),
                    erp_value=None if field["erpValue"] is None else str(field["erpValue"]),
                    diff=field["diff"],
                    matched=field["matched"],
                    recommended=None if field["recommended"] is None else str(field["recommended"]),
                )
            )
        tx_count += 1

    job.current_run_id = run.id
    job.receipt_count = len(evidence_items)
    job.slip_count = len({row["slip_no"] for row in parsed_rows if row.get("slip_no")})
    job.transaction_count = tx_count
    job.state = "검토 중"
    job.progress = 100
    job.progress_label = "담당자 검토"
    run.state = "완료"
    run.finished_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(job)
    return job


async def create_job(
    db: AsyncSession,
    user: dict[str, Any],
    *,
    name: str,
    month: str,
    department: str,
    sample: bool,
    file_bytes: bytes | None,
    filename: str | None,
) -> dict[str, Any]:
    require_admin(user)
    title = name.strip()
    if not title:
        raise ApiError(400, "VALIDATION_ERROR", "작업명을 입력해 주세요.")
    if not month:
        raise ApiError(400, "VALIDATION_ERROR", "정산월을 선택해 주세요.")
    if not sample:
        if not filename or not filename.lower().endswith(".xlsx"):
            raise ApiError(400, "VALIDATION_ERROR", "ERP 전표 엑셀을 확인하세요.")
        if not file_bytes:
            raise ApiError(400, "VALIDATION_ERROR", "ERP 전표 엑셀을 확인하세요.")
    preview = await preview_receipts(db, month, department)
    if preview["empty"]:
        raise ApiError(400, "VALIDATION_ERROR", "해당 범위에 제출된 영수증이 없습니다.")
    job = VerifyJob(
        id=new_id("job"),
        name=title,
        month=month,
        department=department or "전체 부서",
        state="분석 중",
        created_by=user.get("id") or "",
        progress=5,
        progress_label="작업 등록",
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    job = await process_job(db, job, sample=sample, file_bytes=file_bytes, filename=filename)
    return job_public(job, await status_counts(db, job))


async def rerun_job(db: AsyncSession, user: dict[str, Any], job_id: str) -> dict[str, Any]:
    require_admin(user)
    job = await require_job(db, job_id)
    latest_file = (
        await db.scalars(
            select(VerifyJobFile).where(VerifyJobFile.job_id == job.id).order_by(VerifyJobFile.created_at.desc())
        )
    ).first()
    sample = latest_file is None or latest_file.kind == "sample"
    file_bytes = None
    filename = latest_file.filename if latest_file else "sample.xlsx"
    if latest_file and latest_file.path:
        target = settings.UPLOAD_DIR / latest_file.path
        if target.is_file():
            file_bytes = target.read_bytes()
            sample = False
    job = await process_job(db, job, sample=sample, file_bytes=file_bytes, filename=filename)
    return job_public(job, await status_counts(db, job))


async def list_jobs(db: AsyncSession, user: dict[str, Any], page: int, size: int) -> dict[str, Any]:
    require_admin(user)
    size = 20 if size <= 0 else min(size, 50)
    page = max(page, 1)
    total = await db.scalar(select(func.count()).select_from(VerifyJob)) or 0
    jobs = (
        await db.scalars(select(VerifyJob).order_by(VerifyJob.created_at.desc()).offset((page - 1) * size).limit(size))
    ).all()
    items = []
    for job in jobs:
        items.append(job_public(job, await status_counts(db, job)))
    return {"items": items, "page": page, "size": size, "total": int(total)}


async def get_job(db: AsyncSession, user: dict[str, Any], job_id: str) -> dict[str, Any]:
    require_admin(user)
    job = await require_job(db, job_id)
    files = (
        await db.scalars(select(VerifyJobFile).where(VerifyJobFile.job_id == job.id).order_by(VerifyJobFile.created_at.desc()))
    ).all()
    payload = job_public(job, await status_counts(db, job))
    payload["files"] = [
        {
            "id": item.id,
            "filename": item.filename,
            "kind": item.kind,
            "state": item.state,
            "failReason": item.fail_reason,
        }
        for item in files
    ]
    return payload


def _dept_filter(department: str | None) -> str | None:
    if not department or department in ALL_DEPT:
        return None
    return department


async def _current_transactions(
    db: AsyncSession,
    job: VerifyJob,
    department: str | None = None,
) -> list[VerifyTransaction]:
    if not job.current_run_id:
        return []
    stmt = select(VerifyTransaction).where(
        VerifyTransaction.job_id == job.id,
        VerifyTransaction.run_id == job.current_run_id,
    )
    dept = _dept_filter(department)
    if dept:
        stmt = stmt.where(VerifyTransaction.department == dept)
    stmt = stmt.order_by(VerifyTransaction.sort_key, VerifyTransaction.id)
    return list((await db.scalars(stmt)).all())


def tx_list_item(row: VerifyTransaction) -> dict[str, Any]:
    receipt = row.receipt_values or {}
    erp = row.erp_values or {}
    cost = None
    if receipt.get("total") is not None and receipt.get("vat") is not None:
        cost = as_money(receipt.get("total")) - as_money(receipt.get("vat"))
    return {
        "id": row.id,
        "receiptId": row.receipt_id,
        "displayKey": row.display_key,
        "personId": row.employee_id,
        "personName": row.employee_name,
        "department": row.department,
        "slip": row.slip_no,
        "date": receipt.get("date") or erp.get("date"),
        "shop": receipt.get("shop") or erp.get("shop"),
        "total": receipt.get("total") if receipt.get("total") is not None else erp.get("total"),
        "erpTotal": erp.get("total"),
        "judgment": row.judgment,
        "status": row.status,
        "reason": row.reason,
        "unmatched": row.unmatched,
        "duplicate": row.duplicate,
        "requested": row.requested,
        "extractedCount": sum(1 for field in FIVE_FIELDS if receipt.get(field) not in (None, "")),
        "imageUrl": row.image_url,
        "ai": {
            "shop": receipt.get("shop"),
            "date": receipt.get("date"),
            "total": receipt.get("total"),
            "supply": receipt.get("supply"),
            "vat": receipt.get("vat"),
            "cost": cost,
        },
        "erp": None if row.erp_values is None else {**erp, "rows": row.erp_rows or []},
        "history": [],
        "candidates": row.candidates or [],
    }


async def dashboard(db: AsyncSession, user: dict[str, Any], job_id: str, department: str | None) -> dict[str, Any]:
    require_admin(user)
    job = await require_job(db, job_id)
    rows = await _current_transactions(db, job, department)
    judgments = {"일치": 0, "불일치": 0, "확인 필요": 0}
    departments: dict[str, dict[str, int]] = {}
    done = 0
    unmatched = 0
    duplicate = 0
    for row in rows:
        judgments[row.judgment] = judgments.get(row.judgment, 0) + 1
        bucket = departments.setdefault(row.department or "미확인", {"all": 0, "일치": 0, "불일치": 0, "확인 필요": 0})
        bucket["all"] += 1
        bucket[row.judgment] = bucket.get(row.judgment, 0) + 1
        if row.status == "검증 완료":
            done += 1
        if row.unmatched:
            unmatched += 1
        if row.duplicate:
            duplicate += 1
    total = len(rows)
    priority = [
        tx_list_item(row)
        for row in rows
        if row.judgment != "일치" and row.status != "검증 완료"
    ][:5]
    return {
        "job": job_public(job, await status_counts(db, job)),
        "total": total,
        "judgments": judgments,
        "unmatched": unmatched,
        "duplicate": duplicate,
        "done": done,
        "progressPct": round(done / (total or 1) * 100),
        "departments": [{"dept": key, **value} for key, value in departments.items()],
        "priority": priority,
    }


def _matches_view(row: VerifyTransaction, view: str, filt: str | None) -> bool:
    if not filt or filt == "전체":
        return True
    receipt = row.receipt_values or {}
    if view == "analysis":
        unread = any(receipt.get(field) in (None, "") for field in FIVE_FIELDS)
        return unread if filt == "미인식 포함" else not unread
    if view == "erp":
        if filt == "미매칭":
            return row.unmatched
        if filt == "중복 의심":
            return row.duplicate
        return row.judgment == filt
    return row.status == filt


def _matches_query(row: VerifyTransaction, query: str | None) -> bool:
    if not query:
        return True
    receipt = row.receipt_values or {}
    erp = row.erp_values or {}
    haystack = " ".join(
        str(part or "")
        for part in [
            row.display_key,
            row.slip_no,
            row.reason,
            receipt.get("shop"),
            erp.get("shop"),
            receipt.get("date"),
            erp.get("date"),
            receipt.get("total"),
            row.employee_name,
        ]
    )
    return query.strip().lower() in haystack.lower()


async def list_transactions(
    db: AsyncSession,
    user: dict[str, Any],
    job_id: str,
    *,
    view: str,
    department: str | None,
    filt: str | None,
    query: str | None,
    page: int,
    size: int,
    cursor: str | None,
) -> dict[str, Any]:
    require_admin(user)
    job = await require_job(db, job_id)
    size = size if size in {10, 20, 50} else 10
    rows = [
        row
        for row in await _current_transactions(db, job, department)
        if _matches_view(row, view, filt) and _matches_query(row, query)
    ]
    if cursor:
        ids = [row.id for row in rows]
        start = ids.index(cursor) + 1 if cursor in ids else 0
        page_rows = rows[start : start + size]
        next_cursor = page_rows[-1].id if len(rows) > start + size else None
        page = 1
    else:
        page = max(page, 1)
        start = (page - 1) * size
        page_rows = rows[start : start + size]
        next_cursor = page_rows[-1].id if start + size < len(rows) else None
    counts_source = [
        row
        for row in await _current_transactions(db, job, department)
        if _matches_query(row, query)
    ]
    filter_counts: dict[str, int] = {"전체": len(counts_source)}
    modes = (
        ["미인식 포함", "핵심값 추출 완료"]
        if view == "analysis"
        else ["일치", "불일치", "확인 필요", "미매칭", "중복 의심"]
        if view == "erp"
        else ["검증 대기", "확인 필요", "검증 완료"]
    )
    for mode in modes:
        filter_counts[mode] = sum(1 for row in counts_source if _matches_view(row, view, mode))
    return {
        "items": [tx_list_item(row) for row in page_rows],
        "page": page,
        "size": size,
        "total": len(rows),
        "nextCursor": next_cursor,
        "filterCounts": filter_counts,
        "selectedId": page_rows[0].id if page_rows else None,
    }


async def require_tx(db: AsyncSession, job_id: str, tx_id: str) -> tuple[VerifyJob, VerifyTransaction]:
    job = await require_job(db, job_id)
    row = await db.get(VerifyTransaction, tx_id)
    if not row or row.job_id != job.id or row.run_id != job.current_run_id:
        row = (
            await db.scalars(
                select(VerifyTransaction).where(
                    VerifyTransaction.job_id == job.id,
                    VerifyTransaction.run_id == job.current_run_id,
                    or_(VerifyTransaction.display_key == tx_id, VerifyTransaction.receipt_id == tx_id),
                )
            )
        ).first()
    if not row:
        raise ApiError(404, "NOT_FOUND", "거래를 찾을 수 없습니다.")
    return job, row


async def tx_history(db: AsyncSession, job_id: str, display_key: str, receipt_id: str | None) -> list[dict[str, Any]]:
    stmt = select(VerifyAction).where(VerifyAction.job_id == job_id)
    if receipt_id:
        stmt = stmt.where(or_(VerifyAction.transaction_id == receipt_id, VerifyAction.transaction_id == display_key))
    else:
        stmt = stmt.where(VerifyAction.transaction_id == display_key)
    rows = (await db.scalars(stmt.order_by(VerifyAction.id.desc()))).all()
    # also include actions stored against current/previous tx ids via display_key
    extra = (
        await db.scalars(
            select(VerifyAction)
            .where(VerifyAction.job_id == job_id, VerifyAction.transaction_id == display_key)
            .order_by(VerifyAction.id.desc())
        )
    ).all()
    seen = set()
    items = []
    for row in [*rows, *extra]:
        if row.id in seen:
            continue
        seen.add(row.id)
        items.append({"action": row.action, "note": row.note, "actor": row.actor, "at": row.at})
    return items


async def _transaction_source(db: AsyncSession, row: VerifyTransaction) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    receipt_values = row.receipt_values or {}
    compare_ai = {
        "shop": receipt_values.get("shop"),
        "date": receipt_values.get("date"),
        "total": receipt_values.get("total"),
        "supply": receipt_values.get("supply"),
        "vat": receipt_values.get("vat"),
        "cost": None
        if receipt_values.get("total") is None or receipt_values.get("vat") is None
        else as_money(receipt_values.get("total")) - as_money(receipt_values.get("vat")),
    }
    if row.receipt_id:
        mobile = await db.get(Receipt, row.receipt_id)
        if mobile:
            employee = employee_values(mobile)
            ocr = ocr_values(mobile)
            return {**ocr, **compare_ai}, employee, ocr
        web = await db.get(WebReceipt, row.receipt_id)
        if web:
            ai = {**(web.ai or {}), **compare_ai}
            employee = web.employee or {}
            return ai, employee, web.ai or {}
    submitted = row.submitted_values or {}
    employee = {
        **submitted,
        "account": submitted.get("account") or "",
        "sub": submitted.get("sub") or "",
        "project": submitted.get("project") or "",
        "purpose": submitted.get("purpose") or submitted.get("note") or "",
        "companions": submitted.get("companions") or [],
        "note": submitted.get("note") or "",
        "evidenceRequired": bool(submitted.get("evidenceRequired")),
        "evidence": submitted.get("evidence") or [],
    }
    return {**submitted, **compare_ai}, employee, row.ocr_values or {}


async def get_transaction(db: AsyncSession, user: dict[str, Any], job_id: str, tx_id: str) -> dict[str, Any]:
    require_admin(user)
    job, row = await require_tx(db, job_id, tx_id)
    fields = (
        await db.scalars(select(VerifyFieldResult).where(VerifyFieldResult.transaction_id == row.id))
    ).all()
    siblings = await _current_transactions(db, job)
    ids = [item.id for item in siblings]
    index = ids.index(row.id) if row.id in ids else -1
    erp = row.erp_values
    ai, employee, ocr = await _transaction_source(db, row)
    return {
        "id": row.id,
        "receiptId": row.receipt_id,
        "displayKey": row.display_key,
        "personId": row.employee_id,
        "personName": row.employee_name,
        "department": row.department,
        "slip": row.slip_no,
        "imageUrl": row.image_url,
        "status": row.status,
        "reason": row.reason,
        "requested": row.requested,
        "judgment": row.judgment,
        "unmatched": row.unmatched,
        "duplicate": row.duplicate,
        "ai": ai,
        "ocr": ocr,
        "employee": employee,
        "erp": None
        if erp is None
        else {
            **erp,
            "rows": row.erp_rows or [],
        },
        "fields": [
            {
                "field": item.field,
                "receiptValue": item.receipt_value,
                "erpValue": item.erp_value,
                "diff": item.diff,
                "matched": item.matched,
                "recommended": item.recommended,
            }
            for item in fields
        ],
        "candidates": row.candidates or [],
        "history": await tx_history(db, job.id, row.display_key, row.receipt_id),
        "neighbors": {
            "prevId": ids[index - 1] if index > 0 else None,
            "nextId": ids[index + 1] if 0 <= index < len(ids) - 1 else None,
        },
        "receiptVersion": row.receipt_version,
    }


def add_action(
    db: AsyncSession,
    row: VerifyTransaction,
    action: str,
    note: str,
    actor: str,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    db.add(
        VerifyAction(
            job_id=row.job_id,
            transaction_id=row.receipt_id or row.display_key,
            action=action,
            note=note,
            actor=actor,
            at=now_label(),
            before_values=before,
            after_values=after,
            receipt_version=row.receipt_version,
        )
    )


async def _refresh_fields(db: AsyncSession, row: VerifyTransaction) -> None:
    existing = (
        await db.scalars(select(VerifyFieldResult).where(VerifyFieldResult.transaction_id == row.id))
    ).all()
    for item in existing:
        await db.delete(item)
    match = {
        "evidence": {"values": row.receipt_values, "currency": "KRW"} if row.receipt_id else None,
        "bundle": None
        if not row.erp_values
        else {
            **row.erp_values,
            "rows": row.erp_rows,
            "slip_no": row.slip_no,
        },
        "unmatched": row.unmatched,
        "duplicate": row.duplicate,
        "ambiguous": False,
    }
    judged = judge_match(match)
    if row.requested:
        judged["status"] = "확인 필요"
        judged["reason"] = row.reason or judged["reason"]
    elif row.status == "검증 완료" and judged["judgment"] == "일치":
        judged["status"] = "검증 완료"
    row.judgment = judged["judgment"]
    row.status = judged["status"] if row.status != "검증 완료" or judged["judgment"] != "일치" else row.status
    if row.status != "검증 완료":
        row.reason = judged["reason"]
    row.receipt_values = judged["receipt_values"]
    row.erp_values = judged["erp_values"]
    for field in judged["fields"]:
        db.add(
            VerifyFieldResult(
                transaction_id=row.id,
                field=field["field"],
                receipt_value=None if field["receiptValue"] is None else str(field["receiptValue"]),
                erp_value=None if field["erpValue"] is None else str(field["erpValue"]),
                diff=field["diff"],
                matched=field["matched"],
                recommended=None if field["recommended"] is None else str(field["recommended"]),
            )
        )


async def patch_transaction(
    db: AsyncSession,
    user: dict[str, Any],
    job_id: str,
    tx_id: str,
    target: str,
    reason: str,
    values: dict[str, Any],
) -> dict[str, Any]:
    require_admin(user)
    _, row = await require_tx(db, job_id, tx_id)
    if row.status == "검증 완료":
        raise ApiError(409, "CONFLICT", "이미 검증이 완료된 거래입니다.")
    if not reason.strip():
        raise ApiError(400, "VALIDATION_ERROR", "정정 사유를 입력해 주세요.")
    before = {"receipt": row.receipt_values, "erp": row.erp_values}
    if target == "ai":
        nxt = dict(row.receipt_values or {})
        for key in FIVE_FIELDS:
            if key not in values:
                continue
            nxt[key] = as_money(values[key]) if key in {"total", "supply", "vat"} else (values[key] or None)
        row.receipt_values = nxt
        add_action(db, row, "AI 분석값 정정", reason.strip(), user["name"], before, {"receipt": nxt})
    elif target == "erp":
        if not row.erp_values:
            raise ApiError(400, "VALIDATION_ERROR", "연결된 ERP 전표가 없습니다.")
        nxt = dict(row.erp_values)
        for key in FIVE_FIELDS:
            if key not in values:
                continue
            nxt[key] = as_money(values[key]) if key in {"total", "supply", "vat"} else (values[key] or None)
        if "cost" in values:
            nxt["cost"] = as_money(values["cost"])
        elif nxt.get("total") is not None and nxt.get("vat") is not None:
            nxt["cost"] = as_money(nxt["total"]) - as_money(nxt["vat"])
        row.erp_values = nxt
        add_action(db, row, "가상 ERP 정정", reason.strip(), user["name"], before, {"erp": nxt})
    else:
        raise ApiError(400, "VALIDATION_ERROR", "수정 대상이 올바르지 않습니다.")
    row.status = "확인 필요" if row.requested else row.status
    await _refresh_fields(db, row)
    await db.commit()
    return await get_transaction(db, user, job_id, row.id)


async def apply_recommended(db: AsyncSession, user: dict[str, Any], job_id: str, tx_id: str, reason: str) -> dict[str, Any]:
    require_admin(user)
    _, row = await require_tx(db, job_id, tx_id)
    if row.judgment != "불일치":
        raise ApiError(400, "VALIDATION_ERROR", "불일치 거래만 권장값을 반영할 수 있습니다.")
    values = {key: (row.receipt_values or {}).get(key) for key in FIVE_FIELDS}
    if values.get("total") is not None and values.get("vat") is not None:
        values["cost"] = as_money(values["total"]) - as_money(values["vat"])
    return await patch_transaction(db, user, job_id, tx_id, "erp", reason or "권장값 반영", values)


async def approve_transaction(
    db: AsyncSession,
    user: dict[str, Any],
    job_id: str,
    tx_id: str,
    confirmed: bool,
    reason: str,
) -> dict[str, Any]:
    require_admin(user)
    _, row = await require_tx(db, job_id, tx_id)
    if row.status == "검증 완료":
        raise ApiError(409, "CONFLICT", "이미 검증이 완료된 거래입니다.")
    if not confirmed:
        raise ApiError(400, "VALIDATION_ERROR", "확인란을 선택해 주세요.")
    if not reason.strip():
        raise ApiError(400, "VALIDATION_ERROR", "검토 의견을 입력하세요.")
    if row.requested:
        raise ApiError(409, "CONFLICT", "직원 수정 요청이 진행 중입니다.")
    if row.judgment == "불일치":
        raise ApiError(400, "VALIDATION_ERROR", "불일치 항목을 먼저 정정하세요.")
    if row.judgment == "확인 필요" and not reason.strip():
        raise ApiError(400, "VALIDATION_ERROR", "확인 사유를 입력해 주세요.")
    row.status = "검증 완료"
    row.requested = False
    add_action(db, row, "검증 완료", reason.strip(), user["name"])
    await db.commit()
    return await get_transaction(db, user, job_id, row.id)


async def approve_bulk(
    db: AsyncSession,
    user: dict[str, Any],
    job_id: str,
    ids: list[str],
    confirmed: bool,
) -> dict[str, Any]:
    require_admin(user)
    if not confirmed:
        raise ApiError(400, "VALIDATION_ERROR", "확인란을 선택해 주세요.")
    approved: list[str] = []
    for tx_id in ids:
        _, row = await require_tx(db, job_id, tx_id)
        if row.status == "검증 대기" and row.judgment == "일치" and not row.requested:
            row.status = "검증 완료"
            add_action(db, row, "검증 완료", "일괄 확인", user["name"])
            approved.append(row.id)
    if not approved:
        raise ApiError(400, "VALIDATION_ERROR", "이 페이지에 일치하는 검증 대기 거래가 없습니다.")
    await db.commit()
    return {"approvedIds": approved}


async def request_edit(
    db: AsyncSession,
    user: dict[str, Any],
    job_id: str,
    tx_id: str,
    message: str,
) -> dict[str, Any]:
    require_admin(user)
    _, row = await require_tx(db, job_id, tx_id)
    if row.status == "검증 완료":
        raise ApiError(409, "CONFLICT", "이미 검증이 완료된 거래입니다.")
    if not message.strip():
        raise ApiError(400, "VALIDATION_ERROR", "검토 의견을 입력하세요.")
    row.status = "확인 필요"
    row.requested = True
    row.reason = f"직원 수정 요청 중 · {message.strip()}"
    add_action(db, row, "직원 수정 요청", message.strip(), user["name"])
    await db.commit()
    return await get_transaction(db, user, job_id, row.id)


async def link_transaction(
    db: AsyncSession,
    user: dict[str, Any],
    job_id: str,
    tx_id: str,
    row_key: str,
    reason: str,
) -> dict[str, Any]:
    require_admin(user)
    job, row = await require_tx(db, job_id, tx_id)
    if not reason.strip():
        raise ApiError(400, "VALIDATION_ERROR", "연결 사유를 입력해 주세요.")
    erp_rows = (
        await db.scalars(
            select(VerifyErpRow).where(VerifyErpRow.job_id == job.id, VerifyErpRow.run_id == job.current_run_id)
        )
    ).all()
    parsed = [
        {
            "excel_row": item.excel_row,
            "slip_no": item.slip_no,
            "row_key": item.row_key,
            "dept": item.dept,
            "emp_no": item.emp_no,
            "account": item.account,
            "p_value": item.p_value,
            "supply": as_money(item.p_value) if item.row_kind == "vat" else None,
            "debit": as_money(item.debit),
            "shop": item.shop,
            "paid_on": item.paid_on,
            "currency": item.currency,
            "row_kind": item.row_kind,
        }
        for item in erp_rows
    ]
    bundles = bundle_payments(parsed)
    chosen = next((bundle for bundle in bundles if bundle.get("row_key") == row_key), None)
    if not chosen:
        raise ApiError(404, "NOT_FOUND", "연결할 전표 행을 찾을 수 없습니다.")
    occupied = (
        await db.scalars(
            select(VerifyTransaction).where(
                VerifyTransaction.job_id == job.id,
                VerifyTransaction.run_id == job.current_run_id,
                VerifyTransaction.id != row.id,
                VerifyTransaction.slip_no == chosen.get("slip_no"),
            )
        )
    ).all()
    if any((item.erp_rows or []) and (item.erp_rows[0] or {}).get("id") == row_key for item in occupied):
        raise ApiError(409, "CONFLICT", "이미 다른 거래에 연결된 전표입니다.")
    row.erp_values = {
        "date": chosen.get("date"),
        "shop": chosen.get("shop"),
        "total": chosen.get("total"),
        "supply": chosen.get("supply"),
        "vat": chosen.get("vat"),
        "cost": chosen.get("cost"),
    }
    row.erp_rows = [
        {"id": item.get("row_key"), "account": item.get("account"), "debit": item.get("debit"), "shop": item.get("shop")}
        for item in chosen.get("rows") or []
    ]
    row.slip_no = chosen.get("slip_no") or row.slip_no
    row.unmatched = False
    row.duplicate = False
    row.candidates = []
    add_action(db, row, "수동 연결", reason.strip(), user["name"], None, {"rowKey": row_key})
    await _refresh_fields(db, row)
    await db.commit()
    return await get_transaction(db, user, job_id, row.id)


async def export_job(db: AsyncSession, user: dict[str, Any], job_id: str) -> str:
    require_admin(user)
    job = await require_job(db, job_id)
    rows = await _current_transactions(db, job)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["작업", "전표", "행", "원본", "판정", "처리", "근거", "결제일", "거래처", "결제금액", "과세 공급가액", "부가세", "ERP 결제일", "ERP 거래처", "ERP 결제금액", "ERP 과세 공급가액", "ERP 부가세"]
    )
    for row in rows:
        receipt = row.receipt_values or {}
        erp = row.erp_values or {}
        writer.writerow(
            [
                job.name,
                row.slip_no,
                row.display_key,
                row.receipt_id or "",
                row.judgment,
                row.status,
                row.reason,
                receipt.get("date"),
                receipt.get("shop"),
                receipt.get("total"),
                receipt.get("supply"),
                receipt.get("vat"),
                erp.get("date"),
                erp.get("shop"),
                erp.get("total"),
                erp.get("supply"),
                erp.get("vat"),
            ]
        )
    return buffer.getvalue()


async def jobs_catalog(db: AsyncSession) -> dict[str, Any]:
    months, departments = await catalog_scope(db)
    return {"months": months, "departments": departments}
