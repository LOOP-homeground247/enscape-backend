from copy import deepcopy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import verify_password
from app.db.models import Receipt, User, WebErpRow, WebMeta, WebPerson, WebReceipt
from app.web.rules import (
    FIELD_LABELS,
    add_history,
    apply_inspection,
    get_reasons,
    now_label,
    person_status,
    tax_from_amounts,
)
from app.web.seed import seed_web

COST_SKIP_ACCOUNTS = {"부가세대급금", "미지급금원화-법인카드"}


def _user_public(person: WebPerson) -> dict[str, Any]:
    return {
        "id": person.id,
        "employeeId": person.id,
        "name": person.name,
        "department": person.department,
        "role": "일반 사원",
        "admin": False,
    }


def _app_user_public(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "employeeId": user.id,
        "name": user.name,
        "department": user.department,
        "role": "일반 사원",
        "admin": False,
    }


def is_app_user(user: dict[str, Any]) -> bool:
    return str(user.get("id") or "").startswith("usr_")


def admin_user() -> dict[str, Any]:
    return {
        "id": settings.WEB_ADMIN_EMPLOYEE_ID,
        "employeeId": settings.WEB_ADMIN_EMPLOYEE_ID,
        "name": "관리자",
        "department": "재무회계팀",
        "role": "관리자",
        "admin": True,
    }


def with_login_role(user: dict[str, Any], role: str) -> dict[str, Any]:
    if role == "admin":
        return {
            **user,
            "name": "관리자",
            "department": "재무회계팀",
            "role": "관리자",
            "admin": True,
        }
    return {
        **user,
        "role": "일반 사원",
        "admin": False,
    }


def assert_owner(user: dict[str, Any], record: WebReceipt) -> None:
    if not user.get("admin") and record.person_id != user["employeeId"]:
        raise ApiError(403, "FORBIDDEN", "이 영수증을 볼 권한이 없습니다.")


def _money(value: Any) -> float | int | None:
    if value is None or value == "":
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    return int(amount) if amount.is_integer() else amount


def _web_status(status: str) -> str:
    if status == "확인 요청":
        return "확인 필요"
    return status


def _mobile_values(receipt: Receipt) -> dict[str, Any]:
    payload = receipt.payload or {}
    values = payload.get("values") or {}
    total = _money(values.get("total") if values.get("total") not in (None, "") else receipt.total)
    vat = _money(values.get("vat"))
    supply = _money(values.get("supply"))
    exempt = _money(values.get("exempt"))
    cost = receipt.net_amount
    if cost is None and total is not None and vat is not None:
        cost = total - vat
    return {
        "shop": values.get("merchant") or receipt.merchant or None,
        "biz": values.get("biz") or None,
        "date": values.get("date") or receipt.paid_on or None,
        "approval": values.get("approval") or None,
        "total": total,
        "supply": supply,
        "ex": exempt,
        "vat": vat,
        "cost": _money(cost),
        "tax": receipt.tax,
        "region": None,
        "address": None,
        "kind": receipt.doc,
    }


def mobile_list_item(receipt: Receipt, user: User) -> dict[str, Any]:
    payload = receipt.payload or {}
    values = _mobile_values(receipt)
    return {
        "id": receipt.id,
        "personId": user.id,
        "personName": user.name,
        "slip": receipt.id,
        "date": values["date"],
        "shop": values["shop"],
        "account": payload.get("account") or "",
        "sub": payload.get("sub") or receipt.sub or "",
        "region": None,
        "total": values["total"],
        "status": _web_status(receipt.status),
        "reason": " · ".join(receipt.issues or []),
        "purpose": payload.get("note") or payload.get("sub") or receipt.sub or "",
    }


def mobile_detail(receipt: Receipt, user: User, siblings: list[Receipt]) -> dict[str, Any]:
    payload = receipt.payload or {}
    values = _mobile_values(receipt)
    people = payload.get("people") or []
    companions = [
        [item.get("name") or "", item.get("detail") or "", item.get("type") or ""]
        for item in people
        if isinstance(item, dict)
    ]
    evidence = [
        {"name": path.split("/")[-1], "url": f"/api/web/uploads/{path}"}
        for path in (receipt.evidence_paths or [])
    ]
    ids = [item.id for item in siblings]
    index = ids.index(receipt.id) if receipt.id in ids else -1
    employee = {
        **values,
        "account": payload.get("account") or "",
        "sub": payload.get("sub") or receipt.sub or "",
        "project": payload.get("project") or "",
        "purpose": payload.get("note") or payload.get("sub") or receipt.sub or "",
        "companions": companions,
        "note": payload.get("note") or "",
        "evidenceRequired": payload.get("evidenceChoice") == "yes",
        "evidence": evidence,
    }
    return {
        "id": receipt.id,
        "personId": user.id,
        "personName": user.name,
        "department": user.department,
        "slip": receipt.id,
        "imageUrl": f"/api/web/uploads/{receipt.receipt_path}" if receipt.receipt_path else None,
        "status": _web_status(receipt.status),
        "reason": " · ".join(receipt.issues or []),
        "requested": False,
        "ai": values,
        "employee": employee,
        "erp": None,
        "history": [],
        "neighbors": {
            "prevId": ids[index - 1] if index > 0 else None,
            "nextId": ids[index + 1] if 0 <= index < len(ids) - 1 else None,
        },
    }


async def load_mobile_receipts(db: AsyncSession, user_id: str) -> list[Receipt]:
    result = await db.scalars(
        select(Receipt).where(Receipt.user_id == user_id).order_by(Receipt.submitted_at.desc())
    )
    return list(result)


def assert_editable(record: WebReceipt) -> None:
    if record.status == "검증 완료":
        raise ApiError(409, "CONFLICT", "이미 검증이 완료된 영수증입니다.")


def parse_money(value: Any) -> float | int | None:
    if value is None or value == "":
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "VALIDATION_ERROR", "금액을 확인해 주세요.") from exc
    if amount != amount or amount < 0:  # NaN
        raise ApiError(400, "VALIDATION_ERROR", "금액을 확인해 주세요.")
    return int(amount) if amount.is_integer() else amount


def parse_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def as_record(row: WebReceipt) -> dict[str, Any]:
    return {
        "id": row.id,
        "person": row.person_id,
        "slip": row.slip,
        "img": row.img,
        "ai": deepcopy(row.ai),
        "employee": deepcopy(row.employee),
        "submitted": deepcopy(row.submitted),
        "erp": deepcopy(row.erp),
        "erpOriginal": deepcopy(row.erp_original),
        "status": row.status,
        "reason": row.reason or "",
        "history": deepcopy(row.history or []),
        "requested": bool(row.requested),
        "rotation": row.rotation,
    }


def persist_record(row: WebReceipt, record: dict[str, Any]) -> None:
    row.ai = record["ai"]
    row.employee = record["employee"]
    row.submitted = record.get("submitted")
    row.erp = record.get("erp")
    row.erp_original = record.get("erpOriginal")
    row.status = record["status"]
    row.reason = record.get("reason") or ""
    row.history = record.get("history") or []
    row.requested = bool(record.get("requested"))
    flag_modified(row, "ai")
    flag_modified(row, "employee")
    flag_modified(row, "submitted")
    flag_modified(row, "erp")
    flag_modified(row, "erp_original")
    flag_modified(row, "history")


def raw_date(row: list) -> str:
    source = str((row[21] if len(row) > 21 else None) or (row[0] if row else "") or "")
    for index in range(len(source) - 9):
        chunk = source[index : index + 10]
        if len(chunk) == 10 and chunk[4] == "-" and chunk[7] == "-":
            return chunk
    return ""


def matches_month(date: str | None, month: str | None) -> bool:
    if not month or month == "전체":
        return True
    return (date or "")[:7] == month


def matches_region(region: str | None, filt: str | None) -> bool:
    if not filt or filt == "전체":
        return True
    return (region or "미확인") == filt


async def load_people(db: AsyncSession) -> list[WebPerson]:
    result = await db.scalars(select(WebPerson).order_by(WebPerson.id))
    return list(result)


async def load_receipts(db: AsyncSession) -> list[WebReceipt]:
    result = await db.scalars(select(WebReceipt).order_by(WebReceipt.id))
    return list(result)


async def load_meta(db: AsyncSession) -> WebMeta:
    meta = await db.get(WebMeta, 1)
    if meta is None:
        await seed_web(db)
        meta = await db.get(WebMeta, 1)
    if meta is None:
        raise ApiError(500, "VALIDATION_ERROR", "웹 기준정보를 불러오지 못했습니다.")
    return meta


async def load_erp_rows(db: AsyncSession, kind: str = "current") -> list[WebErpRow]:
    result = await db.scalars(select(WebErpRow).where(WebErpRow.kind == kind).order_by(WebErpRow.id))
    return list(result)


def person_map(people: list[WebPerson]) -> dict[str, WebPerson]:
    return {person.id: person for person in people}


def filter_records(
    records: list[WebReceipt],
    people: dict[str, WebPerson],
    filters: dict[str, str | None],
) -> list[WebReceipt]:
    filtered: list[WebReceipt] = []
    for record in records:
        person = people.get(record.person_id)
        ai = record.ai or {}
        employee = record.employee or {}
        if filters.get("personId") and record.person_id != filters["personId"]:
            continue
        if not matches_month(ai.get("date"), filters.get("month")):
            continue
        if not matches_region(ai.get("region"), filters.get("region")):
            continue
        dept = filters.get("dept")
        if dept and dept != "전체" and (person.department if person else None) != dept:
            continue
        slip = filters.get("slip")
        if slip and slip != "전체" and record.slip != slip:
            continue
        status = filters.get("status")
        if status and status != "전체" and record.status != status:
            continue
        query = filters.get("q")
        if query:
            haystack = " ".join(
                str(part or "")
                for part in [
                    ai.get("shop"),
                    ai.get("date"),
                    employee.get("purpose"),
                    record.slip,
                    person.name if person else "",
                    person.department if person else "",
                ]
            ).lower()
            if query.strip().lower() not in haystack:
                continue
        filtered.append(record)
    return filtered


def raw_scope(
    rows: list[WebErpRow],
    filters: dict[str, str | None],
    person_id: str | None = None,
) -> list[WebErpRow]:
    scoped: list[WebErpRow] = []
    for row in rows:
        values = row.values
        if person_id and str(values[5]) != person_id:
            continue
        dept = filters.get("dept")
        if dept and dept != "전체" and str(values[6]) != dept:
            continue
        if not matches_month(raw_date(values), filters.get("month")):
            continue
        scoped.append(row)
    return scoped


def to_list_item(record: WebReceipt, people: dict[str, WebPerson]) -> dict[str, Any]:
    person = people.get(record.person_id)
    ai = record.ai or {}
    employee = record.employee or {}
    return {
        "id": record.id,
        "personId": record.person_id,
        "personName": person.name if person else "",
        "slip": record.slip,
        "date": ai.get("date"),
        "shop": ai.get("shop"),
        "account": employee.get("account") or "",
        "sub": employee.get("sub") or "",
        "region": ai.get("region"),
        "total": employee.get("total"),
        "status": record.status,
        "reason": record.reason or "",
        "purpose": employee.get("purpose") or "",
    }


def to_detail(
    record: WebReceipt,
    people: dict[str, WebPerson],
    siblings: list[WebReceipt],
) -> dict[str, Any]:
    person = people.get(record.person_id)
    ids = [item.id for item in siblings]
    index = ids.index(record.id) if record.id in ids else -1
    return {
        "id": record.id,
        "personId": record.person_id,
        "personName": person.name if person else "",
        "department": person.department if person else "",
        "slip": record.slip,
        "imageUrl": record.img,
        "status": record.status,
        "reason": record.reason or "",
        "requested": bool(record.requested),
        "ai": record.ai,
        "employee": record.employee,
        "erp": record.erp,
        "history": record.history or [],
        "neighbors": {
            "prevId": ids[index - 1] if index > 0 else None,
            "nextId": ids[index + 1] if 0 <= index < len(ids) - 1 else None,
        },
    }


async def login(db: AsyncSession, username: str, password: str, role: str) -> dict[str, Any]:
    ident = username.strip()
    if not ident or not password:
        raise ApiError(400, "VALIDATION_ERROR", "아이디와 비밀번호를 입력해 주세요.")

    login_role = "admin" if role == "admin" else "employee"

    if ident == settings.WEB_ADMIN_EMPLOYEE_ID:
        if password != settings.WEB_DEMO_PASSWORD:
            raise ApiError(401, "UNAUTHORIZED", "아이디 또는 비밀번호를 확인해 주세요.")
        return {"user": with_login_role(admin_user(), login_role)}

    app_user = await db.scalar(select(User).where(User.username == ident.lower()))
    if app_user and verify_password(password, app_user.password_hash):
        return {"user": with_login_role(_app_user_public(app_user), login_role)}

    person = await db.get(WebPerson, ident)
    if person and verify_password(password, person.password_hash):
        return {"user": with_login_role(_user_public(person), login_role)}

    raise ApiError(401, "UNAUTHORIZED", "아이디 또는 비밀번호를 확인해 주세요.")


def verify_admin(username: str, key: str) -> dict[str, Any]:
    if username.strip() != settings.WEB_ADMIN_EMPLOYEE_ID or key.strip() != settings.WEB_ADMIN_KEY:
        raise ApiError(401, "UNAUTHORIZED", "인증키가 일치하지 않습니다.")
    return {"user": admin_user()}


async def catalog(db: AsyncSession) -> dict[str, Any]:
    from app.verify.evidence import catalog_scope

    people = await load_people(db)
    receipts = await load_receipts(db)
    months = list(
        dict.fromkeys(
            (record.ai or {}).get("date", "")[:7]
            for record in receipts
            if (record.ai or {}).get("date")
        )
    )
    extra_months, extra_departments = await catalog_scope(db)
    months = list(dict.fromkeys([*extra_months, *months]))
    departments = list(dict.fromkeys([*extra_departments, *(person.department for person in people)]))
    regions = list(dict.fromkeys(((record.ai or {}).get("region") or "미확인") for record in receipts))
    return {
        "months": months,
        "departments": departments,
        "regions": regions,
        "people": [{"id": person.id, "name": person.name, "dept": person.department} for person in people],
    }


async def batch_status(db: AsyncSession) -> dict[str, Any]:
    meta = await load_meta(db)
    current_rows = await load_erp_rows(db, "current")
    receipts = await load_receipts(db)
    return {
        "running": meta.batch_running,
        "checkedAt": meta.batch_checked_at,
        "number": meta.batch_number,
        "rawRowCount": len(current_rows),
        "slipCount": len({str(row.values[1]) for row in current_rows}),
        "receiptCount": len(receipts),
        "sourceScope": meta.source_scope,
    }


async def rerun_batch(db: AsyncSession, user: dict[str, Any]) -> dict[str, Any]:
    meta = await load_meta(db)
    meta.batch_running = True
    receipts = await load_receipts(db)
    for row in receipts:
        record = as_record(row)
        apply_inspection(record)
        persist_record(row, record)
    meta.batch_checked_at = now_label()
    meta.batch_number += 1
    meta.batch_running = False
    await db.commit()
    return await batch_status(db)


async def list_people(db: AsyncSession, user: dict[str, Any], filters: dict[str, str | None]) -> dict[str, Any]:
    people = await load_people(db)
    receipts = await load_receipts(db)
    current_rows = await load_erp_rows(db, "current")
    items: list[dict[str, Any]] = []
    mapped = person_map(people)

    for person in people:
        person_receipts = filter_records(
            [record for record in receipts if record.person_id == person.id],
            mapped,
            {**filters, "status": None, "q": None},
        )
        raw = raw_scope(current_rows, filters, person.id)
        if not raw and not person_receipts:
            continue
        if filters.get("region") and filters.get("region") != "전체" and not person_receipts:
            continue
        status = (
            person_status([record.status for record in person_receipts])
            if person_receipts
            else "확인 필요"
        )
        items.append(
            {
                "id": person.id,
                "name": person.name,
                "dept": person.department,
                "slipCount": len({str(row.values[1]) for row in raw}),
                "erpCostRowCount": len(
                    [row for row in raw if row.values[14] not in COST_SKIP_ACCOUNTS]
                ),
                "receiptCount": len(person_receipts),
                "issueCount": len([record for record in person_receipts if record.status == "확인 필요"]),
                "doneCount": len([record for record in person_receipts if record.status == "검증 완료"]),
                "status": status,
                "unlinked": len(person_receipts) == 0,
                "slips": [str(row.values[1]) for row in raw],
            }
        )

    status_filter = filters.get("status")
    query = filters.get("q")
    items = [
        item
        for item in items
        if (not status_filter or status_filter == "전체" or item["status"] == status_filter)
        and (
            not query
            or query.strip().lower()
            in " ".join([item["name"], item["dept"], *item["slips"]]).lower()
        )
    ]
    order = ["확인 필요", "검증 대기", "검증 완료"]
    items.sort(key=lambda item: (order.index(item["status"]), -item["receiptCount"]))
    for item in items:
        item.pop("slips", None)
    return {"items": items}


async def get_person(
    db: AsyncSession,
    user: dict[str, Any],
    person_id: str,
    filters: dict[str, str | None],
) -> dict[str, Any]:
    person = await db.get(WebPerson, person_id)
    if not person:
        raise ApiError(404, "NOT_FOUND", "사원을 찾을 수 없습니다.")
    people = person_map(await load_people(db))
    receipts = filter_records(
        [record for record in await load_receipts(db) if record.person_id == person_id],
        people,
        filters,
    )
    raw = raw_scope(await load_erp_rows(db, "current"), filters, person_id)
    all_receipts = [record for record in await load_receipts(db) if record.person_id == person_id]
    return {
        "person": {"id": person.id, "name": person.name, "dept": person.department},
        "status": person_status([record.status for record in receipts]) if receipts else "확인 필요",
        "slipCount": len({str(row.values[1]) for row in raw}),
        "receiptCount": len(receipts),
        "slips": list(dict.fromkeys(str(row.values[1]) for row in raw)),
        "regions": list(
            dict.fromkeys(((record.ai or {}).get("region") or "미확인") for record in all_receipts)
        ),
        "receipts": [to_list_item(record, people) for record in receipts],
    }


async def list_receipts(
    db: AsyncSession,
    user: dict[str, Any],
    filters: dict[str, str | None],
) -> dict[str, Any]:
    if is_app_user(user) and not user.get("admin"):
        app_user = await db.get(User, user["id"])
        if not app_user:
            raise ApiError(401, "UNAUTHORIZED", "로그인이 필요합니다.")
        items = []
        for receipt in await load_mobile_receipts(db, app_user.id):
            item = mobile_list_item(receipt, app_user)
            if filters.get("month") and filters.get("month") != "전체" and (item["date"] or "")[:7] != filters["month"]:
                continue
            if filters.get("status") and filters.get("status") != "전체" and item["status"] != filters["status"]:
                continue
            query = (filters.get("q") or "").strip().lower()
            if query:
                haystack = " ".join(str(part or "") for part in [item["shop"], item["date"], item["purpose"], item["slip"]]).lower()
                if query not in haystack:
                    continue
            items.append(item)
        return {"items": items}

    people = person_map(await load_people(db))
    person_id = filters.get("personId") if user.get("admin") else user["employeeId"]
    records = filter_records(await load_receipts(db), people, {**filters, "personId": person_id})
    return {"items": [to_list_item(record, people) for record in records]}


async def require_receipt(db: AsyncSession, receipt_id: str) -> WebReceipt:
    record = await db.get(WebReceipt, receipt_id)
    if not record:
        raise ApiError(404, "NOT_FOUND", "영수증을 찾을 수 없습니다.")
    return record


async def get_receipt(
    db: AsyncSession,
    user: dict[str, Any],
    receipt_id: str,
    filters: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    mobile = await db.get(Receipt, receipt_id)
    if mobile:
        if not user.get("admin") and mobile.user_id != user["id"]:
            raise ApiError(403, "FORBIDDEN", "이 영수증을 볼 권한이 없습니다.")
        owner = await db.get(User, mobile.user_id)
        if not owner:
            raise ApiError(404, "NOT_FOUND", "영수증을 찾을 수 없습니다.")
        siblings = await load_mobile_receipts(db, owner.id)
        return mobile_detail(mobile, owner, siblings)

    record = await require_receipt(db, receipt_id)
    assert_owner(user, record)
    people = person_map(await load_people(db))
    siblings = filter_records(
        [item for item in await load_receipts(db) if item.person_id == record.person_id],
        people,
        {"slip": (filters or {}).get("slip")},
    )
    return to_detail(record, people, siblings or [record])


async def list_erp_rows(
    db: AsyncSession,
    user: dict[str, Any],
    filters: dict[str, str | None],
) -> dict[str, Any]:
    meta = await load_meta(db)
    person_id = filters.get("personId") if user.get("admin") else user["employeeId"]
    current = raw_scope(await load_erp_rows(db, "current"), filters, person_id)
    original = [
        row
        for row in await load_erp_rows(db, "original")
        if not person_id or str(row.values[5]) == person_id
    ]
    return {
        "headers": meta.raw_headers,
        "items": [
            {
                "rowId": str(row.values[3]),
                "slip": str(row.values[1]),
                "account": str(row.values[14] or ""),
                "sub": "" if row.values[15] is None else str(row.values[15]),
                "debit": row.values[16] if isinstance(row.values[16], (int, float)) else float(row.values[16] or 0),
                "values": row.values,
            }
            for row in current
        ],
        "originalItems": [row.values for row in original],
    }


async def approve_receipt(
    db: AsyncSession,
    user: dict[str, Any],
    receipt_id: str,
    confirmed: bool,
    reason: str,
) -> dict[str, Any]:
    row = await require_receipt(db, receipt_id)
    assert_editable(row)
    record = as_record(row)
    if not confirmed:
        raise ApiError(400, "VALIDATION_ERROR", "확인란을 선택해 주세요.")
    if record["status"] == "확인 필요" and not reason.strip():
        raise ApiError(400, "VALIDATION_ERROR", "확인 사유를 입력해 주세요.")
    employee = record["employee"]
    if employee.get("evidenceRequired") and not employee.get("evidence"):
        raise ApiError(400, "VALIDATION_ERROR", "필수 추가 증빙이 첨부되지 않았습니다.")
    if record["requested"]:
        raise ApiError(409, "CONFLICT", "직원 수정 요청이 진행 중입니다.")
    if any("불일치" in issue for issue in get_reasons(record)):
        raise ApiError(400, "VALIDATION_ERROR", "불일치 항목부터 수정해 주세요.")
    record["status"] = "검증 완료"
    record["reason"] = ""
    record["requested"] = False
    add_history(record, "검증 완료", reason.strip() or "관리자 확인 완료", user["name"])
    persist_record(row, record)
    await db.commit()
    await db.refresh(row)
    return await get_receipt(db, user, receipt_id)


async def approve_bulk(
    db: AsyncSession,
    user: dict[str, Any],
    ids: list[str],
    confirmed: bool,
) -> dict[str, Any]:
    if not confirmed:
        raise ApiError(400, "VALIDATION_ERROR", "확인란을 선택해 주세요.")
    targets: list[WebReceipt] = []
    for receipt_id in ids:
        row = await db.get(WebReceipt, receipt_id)
        if row and row.status == "검증 대기":
            targets.append(row)
    if not targets:
        raise ApiError(400, "VALIDATION_ERROR", "검증 대기 건을 선택해 주세요.")
    approved: list[str] = []
    for row in targets:
        record = as_record(row)
        record["status"] = "검증 완료"
        record["reason"] = ""
        record["requested"] = False
        add_history(record, "검증 완료", "일괄 검증 확인", user["name"])
        persist_record(row, record)
        approved.append(row.id)
    await db.commit()
    return {"approvedIds": approved}


async def request_edit(
    db: AsyncSession,
    user: dict[str, Any],
    receipt_id: str,
    message: str,
) -> dict[str, Any]:
    row = await require_receipt(db, receipt_id)
    assert_editable(row)
    if not message.strip():
        raise ApiError(400, "VALIDATION_ERROR", "요청 내용을 입력해 주세요.")
    record = as_record(row)
    record["status"] = "확인 필요"
    record["reason"] = f"직원 수정 요청 중 · {message.strip()}"
    record["requested"] = True
    add_history(record, "직원 수정 요청", message.strip(), user["name"])
    persist_record(row, record)
    await db.commit()
    await db.refresh(row)
    return await get_receipt(db, user, receipt_id)


def apply_employee_values(
    record: dict[str, Any],
    values: dict[str, Any],
    evidence_required: bool | None,
) -> dict[str, Any]:
    numeric = {"total", "supply", "ex", "vat"}
    keys = [
        "shop",
        "biz",
        "date",
        "approval",
        "total",
        "supply",
        "ex",
        "vat",
        "account",
        "sub",
        "purpose",
        "project",
        "note",
    ]
    nxt = deepcopy(record["employee"])
    for key in keys:
        if key not in values:
            continue
        if key in numeric:
            nxt[key] = parse_money(values[key])
        else:
            nxt[key] = parse_text(values[key]) or ""
    if nxt.get("total") is not None and nxt.get("vat") is not None and nxt["total"] < nxt["vat"]:
        raise ApiError(400, "VALIDATION_ERROR", "부가세가 총 결제금액보다 큽니다.")
    nxt["cost"] = nxt["total"] - nxt["vat"] if nxt.get("total") is not None and nxt.get("vat") is not None else None
    if isinstance(evidence_required, bool):
        nxt["evidenceRequired"] = evidence_required
    return nxt


async def patch_receipt(
    db: AsyncSession,
    user: dict[str, Any],
    receipt_id: str,
    target: str,
    reason: str,
    values: dict[str, Any],
    evidence_required: bool | None = None,
) -> dict[str, Any]:
    row = await require_receipt(db, receipt_id)
    assert_editable(row)
    if not reason.strip():
        raise ApiError(400, "VALIDATION_ERROR", "정정 사유를 입력해 주세요.")
    record = as_record(row)

    if target == "employee":
        before = deepcopy(record["employee"])
        record["employee"] = apply_employee_values(record, values, evidence_required)
        changes = [
            f"{FIELD_LABELS.get(key, key)} 정정"
            for key in values
            if before.get(key) != record["employee"].get(key)
        ]
        add_history(record, "직접 수정", f"{reason.strip()} / {', '.join(changes)}", user["name"])
    elif target == "ai":
        nxt = deepcopy(record["ai"])
        for key in ("shop", "biz", "date", "approval", "region", "address"):
            if key in values:
                nxt[key] = parse_text(values[key])
        for key in ("total", "supply", "ex", "vat"):
            if key in values:
                nxt[key] = parse_money(values[key])
        nxt["cost"] = nxt["total"] - nxt["vat"] if nxt.get("total") is not None and nxt.get("vat") is not None else None
        nxt["tax"] = tax_from_amounts(nxt.get("vat"), nxt.get("ex"))
        record["ai"] = nxt
        add_history(record, "AI 분석값 정정", reason.strip(), user["name"])
    elif target == "erp":
        if not record.get("erp"):
            raise ApiError(400, "VALIDATION_ERROR", "연결된 ERP 전표가 없습니다.")
        nxt = deepcopy(record["erp"])
        nxt["rows"] = [deepcopy(item) for item in nxt.get("rows") or []]
        if "shop" in values:
            nxt["shop"] = parse_text(values["shop"])
        if "biz" in values:
            nxt["biz"] = parse_text(values["biz"])
        if "date" in values:
            nxt["date"] = parse_text(values["date"])
        if "supply" in values:
            nxt["supply"] = parse_money(values["supply"])
        if "vat" in values:
            nxt["vat"] = parse_money(values["vat"])
        if "cost" in values:
            nxt["cost"] = parse_money(values["cost"])
        if nxt.get("supply") is not None and nxt.get("cost") is not None and nxt["supply"] > nxt["cost"]:
            raise ApiError(400, "VALIDATION_ERROR", "공급가액이 비용처리 금액보다 큽니다.")
        nxt["total"] = nxt["cost"] + nxt["vat"] if nxt.get("cost") is not None and nxt.get("vat") is not None else None
        nxt["ex"] = nxt["cost"] - nxt["supply"] if nxt.get("supply") is not None and nxt.get("cost") is not None else None
        nxt["tax"] = tax_from_amounts(nxt.get("vat"), nxt.get("ex"))
        nxt["rows"] = [
            {
                **item,
                "shop": nxt.get("shop"),
                "biz": nxt.get("biz"),
                "debit": nxt.get("vat") if item.get("account") == "부가세대급금" else (nxt.get("cost") if index == 0 else item.get("debit")),
                "m2": nxt.get("supply") if item.get("account") == "부가세대급금" else item.get("m2"),
                "m3": nxt.get("date") if item.get("account") == "부가세대급금" else item.get("m3"),
            }
            for index, item in enumerate(nxt["rows"])
        ]
        current_rows = await load_erp_rows(db, "current")
        by_id = {str(item.values[3]): item for item in current_rows}
        for erp_row in nxt["rows"]:
            raw = by_id.get(str(erp_row.get("id")))
            if not raw:
                continue
            values_row = list(raw.values)
            values_row[16] = erp_row.get("debit")
            values_row[15] = erp_row.get("m2")
            values_row[22] = erp_row.get("shop")
            values_row[23] = erp_row.get("biz")
            if erp_row.get("account") == "부가세대급금":
                values_row[26] = erp_row.get("m3")
            elif nxt.get("date") and str(values_row[21] or "").startswith(tuple("0123456789")):
                text = str(values_row[21])
                if len(text) >= 10 and text[4] == "-" and text[7] == "-":
                    values_row[21] = nxt["date"] + text[10:]
            raw.values = values_row
            flag_modified(raw, "values")
        record["erp"] = nxt
        add_history(record, "가상 ERP 정정", reason.strip(), user["name"])
    else:
        raise ApiError(400, "VALIDATION_ERROR", "수정 대상이 올바르지 않습니다.")

    apply_inspection(record)
    persist_record(row, record)
    await db.commit()
    await db.refresh(row)
    return await get_receipt(db, user, receipt_id)


async def resubmit_receipt(
    db: AsyncSession,
    user: dict[str, Any],
    receipt_id: str,
    payload: dict[str, Any],
    files: list[tuple[str, str, bytes]],
) -> dict[str, Any]:
    row = await require_receipt(db, receipt_id)
    assert_owner(user, row)
    if user.get("admin"):
        raise ApiError(403, "FORBIDDEN", "일반 사원만 재제출할 수 있습니다.")
    if not row.requested:
        raise ApiError(409, "CONFLICT", "수정 요청이 없는 영수증입니다.")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise ApiError(400, "VALIDATION_ERROR", "수정 사유를 입력해 주세요.")
    if not payload.get("confirmed"):
        raise ApiError(400, "VALIDATION_ERROR", "원본 및 입력값 확인란을 선택해 주세요.")

    record = as_record(row)
    nxt = apply_employee_values(record, payload.get("values") or {}, payload.get("evidenceRequired"))
    evidence = list(nxt.get("evidence") or [])
    import base64

    for filename, content_type, data in files:
        evidence.append(
            {
                "name": filename,
                "url": f"data:{content_type or 'application/octet-stream'};base64,{base64.b64encode(data).decode('ascii')}",
            }
        )
    nxt["evidence"] = evidence
    if nxt.get("evidenceRequired") and not nxt.get("evidence"):
        raise ApiError(400, "VALIDATION_ERROR", "필수 증빙을 첨부해 주세요.")
    record["employee"] = nxt
    record["requested"] = False
    add_history(record, "재제출", reason, user["name"])
    apply_inspection(record)
    persist_record(row, record)
    await db.commit()
    await db.refresh(row)
    return await get_receipt(db, user, receipt_id)
