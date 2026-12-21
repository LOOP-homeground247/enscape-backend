from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

AMOUNT_KEYS = ("total", "supply", "exempt", "vat")
SPEC_TO_KEY = {
    "total_amount": "total",
    "taxable_supply_amount": "supply",
    "tax_exempt_amount": "exempt",
    "vat_amount": "vat",
}
KEY_TO_SPEC = {value: key for key, value in SPEC_TO_KEY.items()}
FIELD_LABELS = {
    "total": "총 결제금액",
    "supply": "과세 물품 공급가액",
    "exempt": "면세 물품가액",
    "vat": "부가세",
}
FORMULAS = {
    "total": "S + E + V",
    "supply": "T - E - V",
    "exempt": "T - S - V",
    "vat": "T - S - E",
}
INDEPENDENT_SOURCES = {"OCR", "AI_EXTRACTED", "USER", "APPROVED_RULE"}
CURRENCY_SCALE = {
    "KRW": 0,
    "JPY": 0,
    "USD": 2,
    "EUR": 2,
    "CNY": 2,
}
TAX_KINDS = {"unknown", "taxable", "exempt", "mixed", "foreign"}


def as_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def currency_scale(currency: str) -> int:
    return CURRENCY_SCALE.get(currency.upper(), 2)


def source_from_state(state: str | None, has_value: bool) -> str:
    if not has_value:
        return "NONE"
    if state == "ai":
        return "AI_EXTRACTED"
    if state == "calculated":
        return "CALCULATED"
    if state in {"entered", "zero"}:
        return "USER"
    if state == "ocr":
        return "OCR"
    return "USER" if has_value else "NONE"


def parse_amount(value: Any, currency: str) -> tuple[str, Decimal | None]:
    if value is None:
        return "missing", None
    if isinstance(value, bool):
        return "invalid", None
    if isinstance(value, Decimal):
        amount = value
    else:
        text = as_text(value).replace(",", "")
        if text == "":
            return "missing", None
        try:
            amount = Decimal(text)
        except (InvalidOperation, ValueError):
            return "invalid", None
    if not amount.is_finite() or amount < 0:
        return "invalid", None
    scale = currency_scale(currency)
    quantized = amount.quantize(Decimal("1").scaleb(-scale))
    if quantized != amount:
        return "invalid", None
    return "ok", quantized


def money_text(value: Decimal | None, currency: str) -> str | None:
    if value is None:
        return None
    scale = currency_scale(currency)
    return f"{value:.{scale}f}"


def format_amount(value: Decimal | None, currency: str) -> str:
    if value is None:
        return "미확인"
    scale = currency_scale(currency)
    formatted = f"{value:,.{scale}f}"
    return f"{formatted}원" if currency.upper() == "KRW" else f"{formatted} {currency.upper()}"


def _field_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict) and ("value" in raw or "source" in raw or "confirmed" in raw):
        return raw
    return {"value": raw}


def normalize_request(payload: dict[str, Any]) -> dict[str, Any]:
    currency = as_text(payload.get("currency") or "KRW").upper() or "KRW"
    tax = as_text(payload.get("tax") or payload.get("tax_type") or "unknown") or "unknown"
    if tax not in TAX_KINDS:
        tax = "unknown"
    composition = payload.get("compositionComplete")
    if composition is None:
        composition = payload.get("composition_complete")
    same_scope = payload.get("samePaymentScope")
    if same_scope is None:
        same_scope = payload.get("same_payment_scope")
    values = payload.get("values") if isinstance(payload.get("values"), dict) else {}
    states = payload.get("states") if isinstance(payload.get("states"), dict) else {}
    checks = payload.get("fieldChecks") if isinstance(payload.get("fieldChecks"), dict) else {}
    amounts = payload.get("amounts") if isinstance(payload.get("amounts"), dict) else {}

    fields: dict[str, dict[str, Any]] = {}
    for key in AMOUNT_KEYS:
        spec_key = KEY_TO_SPEC[key]
        raw = amounts.get(spec_key, amounts.get(key, values.get(key, "")))
        item = _field_payload(raw)
        state = as_text(states.get(key))
        parsed_kind, parsed_value = parse_amount(item.get("value"), currency)
        has_value = parsed_kind == "ok"
        source = as_text(item.get("source")) or source_from_state(state, has_value)
        if parsed_kind != "ok":
            source = "NONE" if parsed_kind == "missing" else source or "NONE"
        confirmed = item.get("confirmed")
        if confirmed is None:
            confirmed = bool(checks.get(key))
        fields[key] = {
            "raw": item.get("value"),
            "kind": parsed_kind,
            "value": parsed_value,
            "source": source,
            "confirmed": bool(confirmed),
            "state": state,
        }
        if state in {"unknown", "na"} and parsed_kind == "ok" and as_text(item.get("value")) == "":
            fields[key]["kind"] = "missing"
            fields[key]["value"] = None
            fields[key]["source"] = "NONE"

    return {
        "currency": currency,
        "tax": tax,
        "composition_complete": bool(composition),
        "same_payment_scope": True if same_scope is None else bool(same_scope),
        "fields": fields,
    }


def _present(field: dict[str, Any]) -> bool:
    return field["kind"] == "ok" and field["value"] is not None


def _independent(field: dict[str, Any]) -> bool:
    return _present(field) and field["source"] in INDEPENDENT_SOURCES


def _derive(target: str, values: dict[str, Decimal]) -> Decimal:
    total = values.get("total")
    supply = values.get("supply")
    exempt = values.get("exempt")
    vat = values.get("vat")
    if target == "total":
        return (supply or Decimal(0)) + (exempt or Decimal(0)) + (vat or Decimal(0))
    if target == "supply":
        return (total or Decimal(0)) - (exempt or Decimal(0)) - (vat or Decimal(0))
    if target == "exempt":
        return (total or Decimal(0)) - (supply or Decimal(0)) - (vat or Decimal(0))
    return (total or Decimal(0)) - (supply or Decimal(0)) - (exempt or Decimal(0))


def _classification_conflict(tax: str, values: dict[str, Decimal | None]) -> str | None:
    total = values.get("total")
    supply = values.get("supply")
    exempt = values.get("exempt")
    vat = values.get("vat")
    if tax == "taxable" and exempt is not None and exempt != 0:
        return "과세 거래인데 면세 물품가액이 있습니다. 원본 또는 입력값을 확인해 주세요."
    if tax == "exempt":
        if supply is not None and supply != 0:
            return "면세 거래인데 과세 공급가액이 있습니다. 원본 또는 입력값을 확인해 주세요."
        if vat is not None and vat != 0:
            return "면세 거래인데 부가세가 있습니다. 원본 또는 입력값을 확인해 주세요."
        if total is not None and exempt is not None and exempt != total:
            return "면세 거래의 면세 물품가액이 총 결제금액과 다릅니다. 원본 또는 입력값을 확인해 주세요."
    return None


def validate_amounts(payload: dict[str, Any]) -> dict[str, Any]:
    data = normalize_request(payload)
    currency = data["currency"]
    tax = data["tax"]
    fields = data["fields"]
    warnings: list[str] = []
    suggestions: list[dict[str, Any]] = []

    invalid_fields = [key for key, field in fields.items() if field["kind"] == "invalid"]
    if invalid_fields:
        labels = ", ".join(FIELD_LABELS[key] for key in invalid_fields)
        return _result(
            currency=currency,
            status="INVALID",
            message=f"{labels} 값이 올바르지 않습니다. 음수이거나 형식을 확인해 주세요.",
            warnings=warnings,
        )

    present = {key: field["value"] for key, field in fields.items() if _present(field)}
    total = present.get("total")
    vat = present.get("vat")
    if total is not None and vat is not None and vat > total:
        return _result(
            currency=currency,
            status="INVALID",
            message="부가세가 총 결제금액보다 큽니다. 원본 또는 입력값을 확인해 주세요.",
            net=None,
            expense=None,
            warnings=warnings,
        )

    conflict = _classification_conflict(tax, {key: present.get(key) for key in AMOUNT_KEYS})
    if conflict:
        net, expense, expense_status = _net_expense(fields, None, currency)
        return _result(
            currency=currency,
            status="MISMATCH",
            message=conflict,
            net=net,
            expense=expense,
            expense_status=expense_status,
            warnings=warnings,
        )

    missing = [key for key in AMOUNT_KEYS if not _present(fields[key])]
    independent_count = sum(1 for key in AMOUNT_KEYS if _independent(fields[key]))
    calculated_keys = [key for key in AMOUNT_KEYS if fields[key]["source"] == "CALCULATED" and _present(fields[key])]
    composition_ready = data["composition_complete"] and data["same_payment_scope"]

    difference = None
    status = "INSUFFICIENT"
    message = "부가세 또는 세액 구성을 확인할 수 없어 역산할 수 없습니다. 미확인 상태로 재무팀에 전달할 수 있습니다."
    independently_verified = False

    if len(missing) == 0:
        expected = present["supply"] + present["exempt"] + present["vat"]
        difference = present["total"] - expected
        if difference != 0 and independent_count >= 3:
            status = "MISMATCH"
            gap = format_amount(abs(difference), currency)
            message = f"총 결제금액과 세액 구성의 합계가 {gap} 차이 납니다. 원본 또는 입력값을 확인해 주세요."
        elif not composition_ready:
            status = "INSUFFICIENT"
            difference = None
            message = "세액 구성 범위가 확인되지 않아 합계 검산을 보류합니다. 미확인 상태로 재무팀에 전달할 수 있습니다."
        elif calculated_keys or independent_count < 4:
            confirmed = all(fields[key]["confirmed"] for key in calculated_keys) if calculated_keys else False
            status = "DERIVED_CONFIRMED" if confirmed else "DERIVED"
            message = "계산값이 포함되어 있어 독립 검산 일치로 보지 않습니다. 계산 출처를 유지한 채 확인해 주세요."
        else:
            status = "MATCHED"
            independently_verified = True
            message = (
                f"금액이 일치합니다. {format_amount(present['supply'], currency).replace('원', '')} + "
                f"{format_amount(present['exempt'], currency).replace('원', '')} + "
                f"{format_amount(present['vat'], currency).replace('원', '')} = "
                f"{format_amount(present['total'], currency)}"
            )
    elif len(missing) == 1 and composition_ready:
        target = missing[0]
        deps = [key for key in AMOUNT_KEYS if key != target]
        if all(_independent(fields[key]) for key in deps):
            derived = _derive(target, present)
            trial = dict(present)
            trial[target] = derived
            derived_conflict = _classification_conflict(tax, {key: trial.get(key) for key in AMOUNT_KEYS})
            total_value = trial.get("total")
            out_of_range = derived < 0 or (
                target != "total" and total_value is not None and derived > total_value
            )
            if out_of_range or derived_conflict:
                status = "MISMATCH"
                message = derived_conflict or (
                    f"{FIELD_LABELS[target]} 계산값이 금액 범위를 벗어나 적용할 수 없습니다. 원본 또는 입력값을 확인해 주세요."
                )
            else:
                status = "DERIVED"
                formula_values = " − ".join(format_amount(present[key], currency).replace("원", "") for key in _formula_order(target))
                if target == "total":
                    formula_values = " + ".join(
                        format_amount(present[key], currency).replace("원", "") for key in ("supply", "exempt", "vat")
                    )
                suggestions.append(
                    {
                        "field": target,
                        "value": money_text(derived, currency),
                        "source": "CALCULATED",
                        "formula": FORMULAS[target],
                        "dependencies": deps,
                        "requiresConfirmation": True,
                    }
                )
                message = (
                    f"{FIELD_LABELS[target]} 계산 후보: {format_amount(derived, currency)} "
                    f"({formula_values}). 영수증 또는 거래 내역을 확인한 후 적용해 주세요."
                )
        else:
            message = "계산에 필요한 금액이 독립적으로 확인되지 않아 역산할 수 없습니다. 미확인 상태로 재무팀에 전달할 수 있습니다."
    elif not composition_ready and len(missing) <= 1:
        message = "세액 구성 범위가 확인되지 않아 역산과 합계 검산을 보류합니다. 미확인 상태로 재무팀에 전달할 수 있습니다."

    suggestion = suggestions[0] if suggestions else None
    net, expense, expense_status = _net_expense(fields, suggestion, currency)
    if status == "INVALID":
        net = None
        expense = None
        expense_status = None

    return _result(
        currency=currency,
        status=status,
        message=message,
        difference=money_text(difference, currency) if difference is not None else None,
        independently_verified=independently_verified,
        suggestions=suggestions,
        net=net,
        expense=expense,
        expense_status=expense_status,
        warnings=warnings,
    )


def _formula_order(target: str) -> tuple[str, ...]:
    if target == "supply":
        return ("total", "exempt", "vat")
    if target == "exempt":
        return ("total", "supply", "vat")
    if target == "vat":
        return ("total", "supply", "exempt")
    return ("supply", "exempt", "vat")


def _net_expense(
    fields: dict[str, dict[str, Any]],
    suggestion: dict[str, Any] | None,
    currency: str,
) -> tuple[str | None, str | None, str | None]:
    total_field = fields["total"]
    vat_field = fields["vat"]
    total = total_field["value"] if _present(total_field) else None
    vat = vat_field["value"] if _present(vat_field) else None
    provisional = False

    if suggestion and suggestion["field"] == "vat" and total is not None and vat is None:
        vat = Decimal(str(suggestion["value"]))
        provisional = True
    if suggestion and suggestion["field"] == "total" and vat is not None and total is None:
        total = Decimal(str(suggestion["value"]))
        provisional = True
    if total_field["source"] == "CALCULATED" or vat_field["source"] == "CALCULATED":
        provisional = True
    if total is None or vat is None or vat > total:
        return None, None, None
    net = total - vat
    text = money_text(net, currency)
    return text, text, "PROVISIONAL" if provisional else "CALCULATED"


def _result(
    *,
    currency: str,
    status: str,
    message: str,
    difference: str | None = None,
    independently_verified: bool = False,
    suggestions: list[dict[str, Any]] | None = None,
    net: str | None = None,
    expense: str | None = None,
    expense_status: str | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "currency": currency,
        "validationStatus": status,
        "validation_status": status,
        "difference": difference,
        "independentlyVerified": independently_verified,
        "independently_verified": independently_verified,
        "suggestions": suggestions or [],
        "netAmount": net,
        "net_amount": net,
        "expenseAmount": expense,
        "expense_amount": expense,
        "expenseStatus": expense_status,
        "expense_status": expense_status,
        "warnings": warnings or [],
        "message": message,
        "blocksProceed": status in {"INVALID", "MISMATCH"},
    }


def amount_issues(payload: dict[str, Any]) -> list[str]:
    result = validate_amounts(payload)
    issues: list[str] = []
    status = result["validationStatus"]
    if status == "INVALID":
        issues.append(result["message"])
    elif status == "MISMATCH":
        issues.append("금액 구성 합계 불일치" if result.get("difference") else result["message"])
    elif status == "INSUFFICIENT" and not payload.get("compositionComplete") and not payload.get("composition_complete"):
        values = payload.get("values") or {}
        if all(as_text(values.get(key)) != "" for key in AMOUNT_KEYS):
            issues.append("세액 구성 범위 미확인")
    elif status in {"DERIVED", "DERIVED_CONFIRMED"}:
        issues.append("계산값 사용 · 재무 확인 필요")
    return issues
