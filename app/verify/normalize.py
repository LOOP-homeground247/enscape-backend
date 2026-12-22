from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

DATE_RE = re.compile(r"(20\d{2})[-./](\d{1,2})[-./](\d{1,2})")
EXCEL_EPOCH = datetime(1899, 12, 30)


def as_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def as_money(value: Any) -> int | float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        amount = float(value)
    else:
        text = str(value).strip().replace(",", "").replace("원", "")
        if not text:
            return None
        try:
            amount = float(text)
        except ValueError:
            return None
    if amount != amount:
        return None
    return int(amount) if amount.is_integer() else amount


def as_date(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        serial = float(value)
        if 20000 <= serial <= 80000:
            return (EXCEL_EPOCH + timedelta(days=serial)).date().isoformat()
    text = str(value).strip()
    match = DATE_RE.search(text)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return datetime(year, month, day).date().isoformat()
    except ValueError:
        return None


def month_of(date: str | None) -> str | None:
    if not date or len(date) < 7:
        return None
    return date[:7]


def same_text(left: Any, right: Any) -> bool:
    if left is None or right is None or left == "" or right == "":
        return False
    return str(left).strip().replace(" ", "") == str(right).strip().replace(" ", "")


def same_money(left: Any, right: Any) -> bool:
    a = as_money(left)
    b = as_money(right)
    if a is None or b is None:
        return False
    return float(a) == float(b)


def money_diff(erp: Any, receipt: Any) -> int | float | None:
    a = as_money(erp)
    b = as_money(receipt)
    if a is None or b is None:
        return None
    gap = float(a) - float(b)
    return int(gap) if gap.is_integer() else gap


FIVE_FIELDS = ("date", "shop", "total", "supply", "vat")
FIELD_LABELS = {
    "date": "결제일",
    "shop": "거래처",
    "total": "결제금액",
    "supply": "과세 공급가액",
    "vat": "부가세",
}
