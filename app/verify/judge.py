from __future__ import annotations

from typing import Any

from app.verify.normalize import (
    FIELD_LABELS,
    FIVE_FIELDS,
    as_money,
    money_diff,
    same_money,
    same_text,
)


def _equal(field: str, left: Any, right: Any) -> bool:
    if field in {"total", "supply", "vat"}:
        return same_money(left, right)
    if field == "date":
        return bool(left) and bool(right) and str(left) == str(right)
    return same_text(left, right)


def field_results(receipt_values: dict[str, Any], erp_values: dict[str, Any] | None) -> list[dict[str, Any]]:
    erp = erp_values or {}
    rows: list[dict[str, Any]] = []
    for field in FIVE_FIELDS:
        left = receipt_values.get(field)
        right = erp.get(field) if erp_values is not None else None
        matched = erp_values is not None and left not in (None, "") and right not in (None, "") and _equal(field, left, right)
        diff = None
        if field in {"total", "supply", "vat"}:
            gap = money_diff(right, left)
            diff = None if gap is None else str(gap)
        elif left not in (None, "") and right not in (None, "") and not matched:
            diff = "다름"
        rows.append(
            {
                "field": field,
                "label": FIELD_LABELS[field],
                "receiptValue": left,
                "erpValue": right,
                "diff": diff,
                "matched": matched,
                "recommended": left if erp_values is not None and left not in (None, "") and not matched else None,
            }
        )
    return rows


def judge_match(match: dict[str, Any]) -> dict[str, Any]:
    evidence = match.get("evidence")
    bundle = match.get("bundle")
    receipt_values = (evidence or {}).get("values") or {field: None for field in FIVE_FIELDS}
    erp_values = None
    if bundle:
        erp_values = {
            "date": bundle.get("date"),
            "shop": bundle.get("shop"),
            "total": bundle.get("total"),
            "supply": bundle.get("supply"),
            "vat": bundle.get("vat"),
            "cost": bundle.get("cost"),
        }
        total = as_money(erp_values.get("total"))
        vat = as_money(erp_values.get("vat"))
        if total is not None and vat is not None:
            erp_values["cost"] = total - vat

    reasons: list[str] = []
    unread = [FIELD_LABELS[field] for field in FIVE_FIELDS if receipt_values.get(field) in (None, "")]
    if evidence is None:
        reasons.append("영수증 누락 의심")
    if bundle is None and match.get("duplicate"):
        reasons.append("중복 의심 · 동일 거래 후보 여러 개")
    elif bundle is None:
        reasons.append("전표 누락 의심")
    if match.get("ambiguous"):
        reasons.append("분할 결제 · 연결 확인")
    currency = (evidence or {}).get("currency") or (bundle or {}).get("currency") or "KRW"
    erp_currency = (bundle or {}).get("currency")
    if bundle and erp_currency and currency and erp_currency != currency:
        reasons.append("통화가 달라 환산 근거 확인 전 비교를 보류합니다")
    if unread and evidence is not None:
        reasons.append("미인식 항목 확인")

    fields = field_results(receipt_values, erp_values)
    mismatches = [item["label"] for item in fields if item["receiptValue"] not in (None, "") and item["erpValue"] not in (None, "") and not item["matched"]]

    if reasons:
        judgment = "확인 필요"
        reason = " · ".join(dict.fromkeys(reasons))
    elif mismatches:
        judgment = "불일치"
        reason = " · ".join(mismatches) + " 값 확인"
    elif any(item["erpValue"] in (None, "") for item in fields):
        judgment = "확인 필요"
        reason = "미인식 항목 확인"
    else:
        judgment = "일치"
        reason = "핵심 5항목 일치"

    status = "검증 대기" if judgment == "일치" else "확인 필요"
    return {
        "judgment": judgment,
        "status": status,
        "reason": reason,
        "receipt_values": receipt_values,
        "erp_values": erp_values,
        "fields": fields,
        "unmatched": bool(match.get("unmatched") or bundle is None and evidence is None or (evidence is None) or (bundle is None and not match.get("duplicate"))),
        "duplicate": bool(match.get("duplicate")),
    }
