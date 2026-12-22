from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Receipt, User, WebPerson, WebReceipt
from app.verify.normalize import as_date, as_money, as_text, month_of

SUBMITTED_STATUSES = {"검증 대기", "확인 요청", "확인 필요", "검증 완료"}


def _five(values: dict[str, Any] | None) -> dict[str, Any]:
    source = values or {}
    shop = as_text(source.get("shop") or source.get("merchant"))
    return {
        "date": as_date(source.get("date")),
        "shop": shop,
        "total": as_money(source.get("total")),
        "supply": as_money(source.get("supply")),
        "vat": as_money(source.get("vat")),
    }


def _fill_missing(primary: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    filled = dict(primary)
    for key, value in fallback.items():
        if filled.get(key) in (None, "") and value not in (None, ""):
            filled[key] = value
    return filled


def _mobile_snapshot(receipt: Receipt, user: User) -> dict[str, Any]:
    payload = receipt.payload or {}
    values = payload.get("values") or {}
    states = payload.get("states") or {}
    submitted = _five(
        {
            "date": values.get("date") or receipt.paid_on,
            "shop": values.get("merchant") or receipt.merchant,
            "total": values.get("total") if values.get("total") not in (None, "") else receipt.total,
            "supply": values.get("supply"),
            "vat": values.get("vat"),
        }
    )
    ocr = {}
    for key, source_key in (("date", "date"), ("shop", "merchant"), ("total", "total"), ("supply", "supply"), ("vat", "vat")):
        if states.get(source_key) == "ai":
            ocr[key] = submitted.get(key)
        else:
            ocr[key] = submitted.get(key) if states.get(source_key) in {None, "", "ai"} else None
    ocr_values = _five({**submitted, **{k: v for k, v in ocr.items() if v is not None}})
    working = _fill_missing(submitted, ocr_values)
    month = receipt.settlement_month or month_of(working.get("date") or receipt.paid_on)
    return {
        "receipt_id": receipt.id,
        "source": "mobile",
        "receipt_version": int(receipt.version or 1),
        "department": user.department,
        "employee_id": user.id,
        "employee_name": user.name,
        "image_url": f"/api/web/uploads/{receipt.receipt_path}" if receipt.receipt_path else None,
        "ocr_values": ocr_values,
        "submitted_values": submitted,
        "values": working,
        "slip_no": receipt.slip_no,
        "currency": as_text(payload.get("currency")) or "KRW",
        "month": month,
        "status": receipt.status,
    }


def _web_snapshot(receipt: WebReceipt, person: WebPerson | None) -> dict[str, Any]:
    ocr_values = _five(receipt.ai)
    submitted = _five(receipt.employee)
    working = _fill_missing(submitted, ocr_values)
    return {
        "receipt_id": receipt.id,
        "source": "web",
        "receipt_version": int(getattr(receipt, "version", 1) or 1),
        "department": person.department if person else "",
        "employee_id": receipt.person_id,
        "employee_name": person.name if person else "",
        "image_url": receipt.img,
        "ocr_values": ocr_values,
        "submitted_values": submitted,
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
        snapshot = _mobile_snapshot(receipt, user)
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
