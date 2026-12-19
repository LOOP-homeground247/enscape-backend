from typing import Any

FIELD_DEFS = [
    ("biz", "사업자등록번호"),
    ("merchant", "거래처"),
    ("date", "결제일자"),
    ("approval", "승인번호"),
    ("total", "총 결제금액"),
    ("supply", "과세 물품 공급가액"),
    ("exempt", "면세 물품가액"),
    ("vat", "부가세"),
]
MONEY_KEYS = ("total", "supply", "exempt", "vat")
DOC_TYPES = {
    "미확인",
    "카드매출전표",
    "현금영수증",
    "세금계산서/계산서",
    "카드사 이용확인서",
    "거래명세표",
    "주문내역",
    "간이영수증",
    "해외 영수증",
    "기타",
}
TAX_KINDS = {"unknown", "taxable", "exempt", "mixed", "foreign"}
FIELD_STATES = {"ai", "entered", "unknown", "na", "zero"}
EVIDENCE_REQUIRED_DOCS = {"거래명세표", "주문내역", "미확인", "기타"}
RECEIPT_STATUSES = {"검증 대기", "확인 요청"}


def as_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def parse_money(value: Any) -> float | None:
    text = as_text(value)
    if text == "":
        return None
    try:
        amount = float(text)
    except ValueError:
        return None
    if amount != amount or amount < 0:  # NaN or negative
        return None
    return amount


def money_of(values: dict[str, Any], key: str) -> float | None:
    return parse_money(values.get(key, ""))


def calc_net(values: dict[str, Any]) -> float | None:
    total = money_of(values, "total")
    vat = money_of(values, "vat")
    if total is None or vat is None or vat > total:
        return None
    return total - vat


def amount_gap(values: dict[str, Any]) -> float | None:
    amounts = [money_of(values, key) for key in MONEY_KEYS]
    if any(value is None for value in amounts):
        return None
    total, supply, exempt, vat = amounts
    return (total or 0) - (supply or 0) - (exempt or 0) - (vat or 0)


def evidence_needed(doc: str) -> bool:
    return doc in EVIDENCE_REQUIRED_DOCS


def evidence_required(doc: str, evidence_choice: str) -> bool:
    return evidence_needed(doc) or evidence_choice == "yes"


def issue_list(payload: dict[str, Any], evidence_count: int) -> list[str]:
    values = payload.get("values") or {}
    states = payload.get("states") or {}
    issues: list[str] = []

    for key, label in FIELD_DEFS:
        if as_text(values.get(key, "")) == "":
            suffix = " 해당 없음 · 적용 여부 확인" if states.get(key) == "na" else " 미확인"
            issues.append(f"{label}{suffix}")

    if any(as_text(values.get(key, "")) != "" and money_of(values, key) is None for key in MONEY_KEYS):
        issues.append("금액 입력 형식 확인")
    if payload.get("tax") == "unknown":
        issues.append("과세·면세 구분 미확인")

    gap = amount_gap(values)
    if gap is not None and gap != 0:
        issues.append("금액 구성 합계 불일치")

    total = money_of(values, "total")
    vat = money_of(values, "vat")
    if total is not None and vat is not None and vat > total:
        issues.append("부가세가 결제금액보다 큼")

    biz = as_text(values.get("biz", ""))
    if biz and len("".join(ch for ch in biz if ch.isdigit())) != 10:
        issues.append("사업자등록번호 형식 확인")

    if evidence_required(as_text(payload.get("doc")), as_text(payload.get("evidenceChoice"))):
        issues.append("추가 증빙 첨부 · 재무 확인 필요" if evidence_count else "추가 결제 증빙 확인 필요")
    return issues


def receipt_status(issues: list[str]) -> str:
    return "확인 요청" if issues else "검증 대기"
