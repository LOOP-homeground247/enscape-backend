from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Receipt, User, WebPerson, WebReceipt
from app.verify.normalize import month_of
from app.web.mobile_view import fill_missing, five_values, mobile_snapshot

SUBMITTED_STATUSES = {"검증 대기", "확인 요청", "확인 필요", "검증 완료"}


def _web_snapshot(receipt: WebReceipt, person: WebPerson | None) -> dict[str, Any]:
    ocr_values = five_values(receipt.ai)
    submitted = five_values(receipt.employee)
    working = fill_missing(submitted, ocr_values)
    employee = receipt.employee or {}
    return {
        "receipt_id": receipt.id,
        "source": "web",
        "receipt_version": int(getattr(receipt, "version", 1) or 1),
        "department": person.department if person else "",
        "employee_id": receipt.person_id,
        "employee_name": person.name if person else "",
        "image_url": receipt.img,
        "ocr_values": {**(receipt.ai or {}), **ocr_values},
        "submitted_values": {**employee, **submitted},
        "employee": employee,
        "values": working,
        "slip_no": receipt.slip,
        "currency": "KRW",
        "month": month_of(working.get("date")),
        "status": receipt.status,
    }


async def list_submitted_evidence(
    db: AsyncSession,
    month: str | None,
    department: str | None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    users = {user.id: user for user in (await db.scalars(select(User))).all()}
    receipts = (await db.scalars(select(Receipt).order_by(Receipt.submitted_at.desc()))).all()
    for receipt in receipts:
        if receipt.status not in SUBMITTED_STATUSES:
            continue
        user = users.get(receipt.user_id)
        if not user:
            continue
        snapshot = mobile_snapshot(receipt, user)
        if month and month not in {"전체", ""} and snapshot.get("month") != month:
            continue
        if department and department not in {"전체 부서", "전체", ""} and snapshot.get("department") != department:
            continue
        items.append(snapshot)

    people = {person.id: person for person in (await db.scalars(select(WebPerson))).all()}
    web_receipts = (await db.scalars(select(WebReceipt).order_by(WebReceipt.id))).all()
    for receipt in web_receipts:
        snapshot = _web_snapshot(receipt, people.get(receipt.person_id))
        if month and month not in {"전체", ""} and snapshot.get("month") != month:
            continue
        if department and department not in {"전체 부서", "전체", ""} and snapshot.get("department") != department:
            continue
        items.append(snapshot)
    return items


async def catalog_scope(db: AsyncSession) -> tuple[list[str], list[str]]:
    evidence = await list_submitted_evidence(db, None, None)
    months = sorted({item["month"] for item in evidence if item.get("month")}, reverse=True)
    departments = list(dict.fromkeys(item["department"] for item in evidence if item.get("department")))
    return months, departments
