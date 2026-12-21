from __future__ import annotations

import json
import re
from typing import Any

from app.schemas.receipts import RecognitionResult
from app.services.receipt_rules import DOC_TYPES, TAX_KINDS

FIELD_KEYS = ("biz", "merchant", "date", "approval", "total", "supply", "exempt", "vat")
MONEY_KEYS = ("total", "supply", "exempt", "vat")
CARD_RE = re.compile(r"(?:\d[ -]?){13,19}")
BIZ_RE = re.compile(r"\b(\d{3})\s*-?\s*(\d{2})\s*-?\s*(\d{5})\b")
DATE_RE = re.compile(
    r"(?<!\d)(20\d{2}|'\d{2}|\d{2})[./년\- ]+(\d{1,2})[./월\- ]+(\d{1,2})(?!\d)"
)
FULL_DATE_RE = re.compile(r"(?<!\d)(20\d{2})[./년\- ]+(\d{1,2})[./월\- ]+(\d{1,2})(?!\d)")
MONEY_RE = re.compile(r"(-?\d{1,3}(?:,\d{3})+|-?\d+)(?:\s*원)?")
DOC_HINTS = (
    ("현금영수증", "현금영수증"),
    ("세금계산서", "세금계산서/계산서"),
    ("계산서", "세금계산서/계산서"),
    ("카드매출", "카드매출전표"),
    ("신용카드", "카드매출전표"),
    ("거래명세", "거래명세표"),
    ("주문", "주문내역"),
    ("간이영수증", "간이영수증"),
)


def _strip_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def extract_json_value(text: str) -> Any:
    cleaned = _strip_fences(text)
    if not cleaned:
        return None
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = cleaned.find(opener)
        end = cleaned.rfind(closer)
        if start < 0 or end <= start:
            continue
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            continue
    return None


def extract_json_object(text: str) -> dict[str, Any] | None:
    parsed = extract_json_value(text)
    return parsed if isinstance(parsed, dict) else None


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def looks_like_card(value: str) -> bool:
    digits = _digits(value)
    return 13 <= len(digits) <= 19 and CARD_RE.search(value) is not None


def normalize_biz(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text or looks_like_card(text):
        return None
    match = BIZ_RE.search(text)
    digits = "".join(match.groups()) if match else _digits(text)
    if len(digits) != 10:
        return None
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def normalize_date(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    match = FULL_DATE_RE.search(text) or DATE_RE.search(text)
    if not match:
        compact = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", _digits(text)[:8] if len(_digits(text)) == 8 else "")
        if compact:
            year, month, day = compact.groups()
            return _valid_date(year, month, day)
        return None
    year, month, day = match.groups()
    year = year.lstrip("'")
    if len(year) == 2:
        year = f"20{year}"
    return _valid_date(year, month, day)


def _valid_date(year: str, month: str, day: str) -> str | None:
    try:
        year_n, month_n, day_n = int(year), int(month), int(day)
    except ValueError:
        return None
    if not (2000 <= year_n <= 2100 and 1 <= month_n <= 12 and 1 <= day_n <= 31):
        return None
    return f"{year_n:04d}-{month_n:02d}-{day_n:02d}"


def normalize_money(value: Any) -> int | float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        amount = float(value)
        return int(amount) if amount.is_integer() else amount
    text = str(value).strip().replace("원", "").replace(",", "")
    if not text or text.lower() in {"null", "none", "-"}:
        return None
    try:
        amount = float(text)
    except ValueError:
        match = MONEY_RE.search(str(value))
        if not match:
            return None
        amount = float(match.group(1).replace(",", ""))
    return int(amount) if amount.is_integer() else amount


def normalize_text(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text or text.lower() in {"null", "none"}:
        return None
    if looks_like_card(text):
        return None
    return text


def infer_doc(text: str, fallback: str = "미확인") -> str:
    for hint, doc in DOC_HINTS:
        if hint in text:
            return doc
    return fallback if fallback in DOC_TYPES else "미확인"


def infer_tax(values: dict[str, Any], hinted: str | None = None) -> str:
    if hinted in TAX_KINDS and hinted != "unknown":
        return hinted
    vat = values.get("vat")
    supply = values.get("supply")
    exempt = values.get("exempt")
    if exempt not in (None, "") and vat in (None, "", 0) and supply in (None, ""):
        return "exempt"
    if vat not in (None, "") and float(vat) > 0 and exempt not in (None, "", 0):
        return "mixed"
    if vat not in (None, "") and float(vat) > 0:
        return "taxable"
    return hinted if hinted in TAX_KINDS else "unknown"


def _first_money_after(text: str, labels: tuple[str, ...]) -> int | float | None:
    for label in labels:
        match = re.search(rf"{label}\s*[:：]?\s*{MONEY_RE.pattern}", text, re.IGNORECASE)
        if match:
            amount = normalize_money(match.group(1))
            if amount is not None:
                return amount
    return None


def _line_value(text: str, labels: tuple[str, ...]) -> str | None:
    for label in labels:
        match = re.search(rf"{label}\s*[:：]?\s*([^\n]+)", text)
        if match:
            value = normalize_text(match.group(1))
            if value:
                return value
    return None


def parse_receipt_text(text: str) -> dict[str, Any]:
    compact = text.replace("\u00a0", " ")
    values: dict[str, Any] = {}
    biz = normalize_biz(compact)
    if biz:
        values["biz"] = biz
    merchant = _line_value(compact, ("상호", "가맹점명", "가맹점", "매장명", "판매처"))
    if not merchant:
        for line in compact.splitlines():
            candidate = normalize_text(line)
            if candidate and not MONEY_RE.fullmatch(candidate.replace(",", "").replace("원", "")):
                if any(token in candidate for token in ("영수증", "전표", "사업자", "전화", "TEL", "주소")):
                    continue
                merchant = candidate
                break
    if merchant:
        values["merchant"] = merchant
    date = normalize_date(compact)
    if date:
        values["date"] = date
    approval = _line_value(compact, ("승인번호", "승인No", "승인 NO", "현금승인"))
    if approval:
        approval_digits = _digits(approval) or approval
        if approval_digits and not looks_like_card(approval_digits) and approval_digits != _digits(values.get("biz", "")):
            values["approval"] = approval_digits
    total = _first_money_after(compact, ("합계", "총액", "결제금액", "승인금액", "받을금액", "총 결제"))
    supply = _first_money_after(compact, ("공급가액", "과세물품가액", "과세매출", "공급가"))
    exempt = _first_money_after(compact, ("면세물품가액", "면세매출", "면세"))
    vat = _first_money_after(compact, ("부가세", "부가가치세", "VAT", "세액"))
    for key, amount in (("total", total), ("supply", supply), ("exempt", exempt), ("vat", vat)):
        if amount is not None:
            values[key] = amount
    return {
        "doc": infer_doc(compact),
        "tax": infer_tax(values),
        "aiNote": "",
        "values": values,
    }


def normalize_payload(payload: dict[str, Any]) -> RecognitionResult:
    raw_values = payload.get("values") if isinstance(payload.get("values"), dict) else payload
    values: dict[str, Any] = {}
    biz = normalize_biz(raw_values.get("biz") or payload.get("biz"))
    if biz:
        values["biz"] = biz
    merchant = normalize_text(raw_values.get("merchant") or payload.get("merchant"))
    if merchant:
        values["merchant"] = merchant
    date = normalize_date(raw_values.get("date") or payload.get("date"))
    if date:
        values["date"] = date
    approval = normalize_text(raw_values.get("approval") or payload.get("approval"))
    if approval:
        approval = _digits(approval) or approval
        if not looks_like_card(approval) and approval != _digits(values.get("biz", "")):
            values["approval"] = approval
    for key in MONEY_KEYS:
        amount = normalize_money(raw_values.get(key) if key in raw_values else payload.get(key))
        if amount is not None:
            values[key] = amount

    doc = str(payload.get("doc") or "미확인").strip() or "미확인"
    if doc not in DOC_TYPES:
        doc = infer_doc(doc)
    tax = str(payload.get("tax") or "unknown").strip() or "unknown"
    if tax not in TAX_KINDS:
        tax = "unknown"
    tax = infer_tax(values, tax)
    ai_note = normalize_text(payload.get("aiNote")) or ""
    states = {key: "ai" for key in FIELD_KEYS if key in values}
    if "exempt" in values and values["exempt"] == 0:
        states["exempt"] = "zero"
    if "vat" in values and values["vat"] == 0:
        states["vat"] = "zero"
    return RecognitionResult(doc=doc, tax=tax, aiNote=ai_note, values=values, states=states)


def parse_model_output(text: str, *, structured: bool) -> RecognitionResult:
    if structured:
        payload = extract_json_object(text)
        if payload:
            return normalize_payload(payload)
    return normalize_payload(parse_receipt_text(text))
