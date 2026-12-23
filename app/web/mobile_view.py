from __future__ import annotations

from typing import Any

from app.db.models import Receipt, User
from app.verify.normalize import as_date, as_money, as_text, month_of

TAX_LABELS = {
    "unknown": "미확인",
    "taxable": "과세",
    "exempt": "면세",
    "mixed": "과세·면세 혼합",
    "foreign": "해외 거래",
}

AI_STATES = {"ai", "calculated", "zero"}
VALUE_KEYS = (
    ("shop", "merchant", False),
    ("biz", "biz", False),
    ("date", "date", False),
    ("approval", "approval", False),
    ("total", "total", True),
    ("supply", "supply", True),
    ("ex", "exempt", True),
    ("vat", "vat", True),
)


def web_status(status: str) -> str:
    if status == "확인 요청":
        return "확인 필요"
    return status


def tax_label(value: Any) -> str | None:
    text = as_text(value)
    if not text:
        return None
    return TAX_LABELS.get(text, text)


def _payload(receipt: Receipt) -> dict[str, Any]:
    return receipt.payload or {}


def _raw_values(receipt: Receipt) -> dict[str, Any]:
    values = _payload(receipt).get("values") or {}
    return values if isinstance(values, dict) else {}


def _states(receipt: Receipt) -> dict[str, Any]:
    states = _payload(receipt).get("states") or {}
    return states if isinstance(states, dict) else {}


def _field_value(receipt: Receipt, web_key: str, source_key: str, money: bool) -> Any:
    values = _raw_values(receipt)
    raw = values.get(source_key)
    if web_key == "shop":
        raw = raw if raw not in (None, "") else receipt.merchant
        return as_text(raw)
    if web_key == "date":
        raw = raw if raw not in (None, "") else receipt.paid_on
        return as_date(raw) or as_text(raw)
    if web_key == "total":
        if raw in (None, ""):
            raw = receipt.total
        return as_money(raw)
    if money:
        return as_money(raw)
    return as_text(raw)


def submitted_values(receipt: Receipt) -> dict[str, Any]:
    mapped = {web_key: _field_value(receipt, web_key, source_key, money) for web_key, source_key, money in VALUE_KEYS}
    total = mapped.get("total")
    vat = mapped.get("vat")
    cost = as_money(receipt.net_amount)
    if cost is None and total is not None and vat is not None:
        cost = total - vat
    mapped.update(
        {
            "cost": cost,
            "tax": tax_label(receipt.tax),
            "region": None,
            "address": None,
            "kind": as_text(receipt.doc),
        }
    )
    return mapped


def ocr_values(receipt: Receipt) -> dict[str, Any]:
    submitted = submitted_values(receipt)
    states = _states(receipt)
    mapped: dict[str, Any] = {}
    for web_key, source_key, _money in VALUE_KEYS:
        state = states.get(source_key)
        mapped[web_key] = submitted.get(web_key) if state in AI_STATES else None
    total = mapped.get("total")
    vat = mapped.get("vat")
    mapped.update(
        {
            "cost": None if total is None or vat is None else total - vat,
            "tax": submitted.get("tax"),
            "region": None,
            "address": None,
            "kind": submitted.get("kind"),
        }
    )
    return mapped


def employee_values(receipt: Receipt) -> dict[str, Any]:
    payload = _payload(receipt)
    people = payload.get("people") or []
    companions = [
        [item.get("name") or "", item.get("detail") or "", item.get("type") or ""]
        for item in people
        if isinstance(item, dict)
    ]
    evidence = [
        {"name": str(path).split("/")[-1], "url": f"/api/web/uploads/{path}"}
        for path in (receipt.evidence_paths or [])
    ]
    note = as_text(payload.get("note")) or ""
    return {
        **submitted_values(receipt),
        "account": as_text(payload.get("account")) or "",
        "sub": as_text(payload.get("sub")) or as_text(receipt.sub) or "",
        "project": as_text(payload.get("project")) or "",
        "purpose": note,
        "companions": companions,
        "note": note,
        "evidenceRequired": payload.get("evidenceChoice") == "yes",
        "evidence": evidence,
    }


def five_values(values: dict[str, Any] | None) -> dict[str, Any]:
    source = values or {}
    return {
        "date": as_date(source.get("date")),
        "shop": as_text(source.get("shop") or source.get("merchant")),
        "total": as_money(source.get("total")),
        "supply": as_money(source.get("supply")),
        "vat": as_money(source.get("vat")),
    }


def fill_missing(primary: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    filled = dict(primary)
    for key, value in fallback.items():
        if filled.get(key) in (None, "") and value not in (None, ""):
            filled[key] = value
    return filled


def settlement_month_of(receipt: Receipt) -> str | None:
    if receipt.settlement_month:
        return receipt.settlement_month
    submitted = submitted_values(receipt)
    return month_of(submitted.get("date") or receipt.paid_on)


def mobile_snapshot(receipt: Receipt, user: User) -> dict[str, Any]:
    submitted = submitted_values(receipt)
    ocr = ocr_values(receipt)
    working = fill_missing(five_values(submitted), five_values(ocr))
    return {
        "receipt_id": receipt.id,
        "source": "mobile",
        "receipt_version": int(receipt.version or 1),
        "department": user.department,
        "employee_id": user.id,
        "employee_name": user.name,
        "image_url": f"/api/web/uploads/{receipt.receipt_path}" if receipt.receipt_path else None,
        "ocr_values": ocr,
        "submitted_values": submitted,
        "employee": employee_values(receipt),
        "values": working,
        "slip_no": receipt.slip_no,
        "currency": as_text(_payload(receipt).get("currency")) or "KRW",
        "month": settlement_month_of(receipt),
        "status": receipt.status,
    }


def mobile_list_item(receipt: Receipt, user: User) -> dict[str, Any]:
    payload = _payload(receipt)
    values = submitted_values(receipt)
    employee = employee_values(receipt)
    return {
        "id": receipt.id,
        "personId": user.id,
        "personName": user.name,
        "slip": receipt.id,
        "date": values["date"],
        "shop": values["shop"],
        "account": employee["account"],
        "sub": employee["sub"],
        "region": None,
        "total": values["total"],
        "status": web_status(receipt.status),
        "reason": " · ".join(receipt.issues or []),
        "purpose": employee["purpose"],
    }


def mobile_detail(receipt: Receipt, user: User, siblings: list[Receipt]) -> dict[str, Any]:
    ids = [item.id for item in siblings]
    index = ids.index(receipt.id) if receipt.id in ids else -1
    return {
        "id": receipt.id,
        "personId": user.id,
        "personName": user.name,
        "department": user.department,
        "slip": receipt.id,
        "imageUrl": f"/api/web/uploads/{receipt.receipt_path}" if receipt.receipt_path else None,
        "status": web_status(receipt.status),
        "reason": " · ".join(receipt.issues or []),
        "requested": False,
        "ai": ocr_values(receipt),
        "employee": employee_values(receipt),
        "erp": None,
        "history": [],
        "neighbors": {
            "prevId": ids[index - 1] if index > 0 else None,
            "nextId": ids[index + 1] if 0 <= index < len(ids) - 1 else None,
        },
    }
