from datetime import datetime

FIELD_LABELS: dict[str, str] = {
    "biz": "사업자등록번호",
    "shop": "거래처",
    "date": "결제일자",
    "approval": "승인번호",
    "total": "총 결제금액",
    "supply": "과세 물품 공급가액",
    "ex": "면세 물품가액 및 부가세 제외 금액",
    "vat": "부가세",
    "cost": "비용처리 금액",
    "tax": "과세·면세 구분",
    "region": "사용 지역",
    "address": "주소",
    "kind": "영수증 유형",
    "account": "계정과목",
    "sub": "세부계정",
    "purpose": "사용 목적",
    "project": "프로젝트",
    "note": "비고사항",
}

COMPARE_KEYS = ("biz", "date", "total", "supply", "ex", "vat", "cost")


def differs(left: object, right: object) -> bool:
    if left is None or right is None or left == "" or right == "":
        return False
    if isinstance(left, (int, float)) or isinstance(right, (int, float)):
        try:
            return float(left) != float(right)
        except (TypeError, ValueError):
            return True
    return str(left).strip().replace(" ", "") != str(right).strip().replace(" ", "")


def get_reasons(record: dict) -> list[str]:
    ai = record.get("ai") or {}
    employee = record.get("employee") or {}
    erp = record.get("erp")
    issues: list[str] = []

    for key in COMPARE_KEYS:
        if differs(ai.get(key), employee.get(key)):
            issues.append(f"직원 {FIELD_LABELS[key]} 불일치")
        if differs(ai.get(key), None if erp is None else erp.get(key)):
            issues.append(f"ERP {FIELD_LABELS[key]} 불일치")

    if erp is not None and differs(ai.get("shop"), erp.get("shop")) and ai.get("biz") != erp.get("biz"):
        issues.append("ERP 거래처 확인")
    if not ai.get("biz") or ai.get("vat") is None or ai.get("supply") is None or ai.get("ex") is None:
        issues.append("영수증 필수 항목/세금 구분 확인")
    if employee.get("evidenceRequired") and not employee.get("evidence"):
        issues.append("추가 증빙 누락")
    if not erp:
        issues.append("전표 매칭 필요")
    if (
        employee.get("total") is not None
        and employee.get("supply") is not None
        and employee.get("ex") is not None
        and employee.get("vat") is not None
        and employee["total"] != employee["supply"] + employee["ex"] + employee["vat"]
    ):
        issues.append("합계 산식 불일치")

    return list(dict.fromkeys(issues))


def apply_inspection(record: dict) -> None:
    issues = get_reasons(record)
    if record.get("requested"):
        issues.insert(0, "직원 수정 요청 진행 중")
    if record.get("status") == "검증 완료" and not issues:
        return
    record["status"] = "확인 필요" if issues else "검증 대기"
    record["reason"] = " · ".join(issues)


def person_status(statuses: list[str]) -> str:
    if any(status == "확인 필요" for status in statuses):
        return "확인 필요"
    if any(status == "검증 대기" for status in statuses):
        return "검증 대기"
    return "검증 완료" if statuses else "확인 필요"


def now_label() -> str:
    now = datetime.now()
    ampm = "오전" if now.hour < 12 else "오후"
    hour12 = now.hour % 12 or 12
    return f"{now.year}. {now.month}. {now.day}. {ampm} {hour12}:{now.minute:02d}:{now.second:02d}"


def add_history(record: dict, action: str, note: str, actor: str) -> None:
    history = list(record.get("history") or [])
    history.append({"action": action, "note": note, "actor": actor, "at": now_label()})
    record["history"] = history


def tax_from_amounts(vat: float | int | None, ex: float | int | None) -> str | None:
    if vat is not None and vat > 0 and ex is not None and ex > 0:
        return "혼합"
    if vat is not None and vat > 0 and ex == 0:
        return "과세"
    if vat == 0:
        return "비과세·면세 확인 필요"
    return None
