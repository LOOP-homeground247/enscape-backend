from __future__ import annotations

from typing import Any

from app.verify.normalize import as_date, as_money, as_text
from app.verify.xlsx import pick_source_sheet, read_xlsx

HEADER_ALIASES = {
    "slip_no": ("전표번호",),
    "row_key": ("전표행번호",),
    "poster": ("기표자",),
    "emp_no": ("기표자사번",),
    "dept": ("기표부서", "귀속부서"),
    "account": ("계정과목",),
    "p_value": ("관리항목값2",),
    "debit": ("차변금액",),
    "credit": ("대변금액",),
    "desc_v": ("적요",),
    "shop": ("거래처",),
    "biz": ("거래처사업자번호",),
    "paid_on": ("관리항목값3",),
    "extra_ab": ("관리항목값4",),
    "currency": ("통화",),
}

LETTER_INDEX = {
    "slip_no": 1,
    "row_key": 3,
    "poster": 4,
    "emp_no": 5,
    "dept": 6,
    "account": 14,
    "p_value": 15,
    "debit": 16,
    "credit": 17,
    "desc_v": 21,
    "shop": 22,
    "biz": 23,
    "paid_on": 26,
    "extra_ab": 27,
    "currency": 28,
}

VAT_ACCOUNT = "부가세대급금"
PAYABLE_PREFIX = "미지급금"


def _looks_like_header(row: list[Any]) -> bool:
    joined = " ".join(str(item) for item in row if item not in (None, ""))
    return "전표번호" in joined or "계정과목" in joined or (row and str(row[0]).strip() == "회계일")


def _header_map(row: list[Any]) -> dict[str, int]:
    labels = {str(item).strip(): index for index, item in enumerate(row) if item not in (None, "")}
    mapping: dict[str, int] = {}
    for key, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in labels:
                mapping[key] = labels[alias]
                break
        mapping.setdefault(key, LETTER_INDEX[key])
    return mapping


def _cell(row: list[Any], mapping: dict[str, int], key: str) -> Any:
    index = mapping[key]
    if index >= len(row):
        return None
    return row[index]


def classify_row(account: str | None) -> str:
    name = account or ""
    if name == VAT_ACCOUNT:
        return "vat"
    if name.startswith(PAYABLE_PREFIX):
        return "payable"
    if name:
        return "cost"
    return "other"


def parse_erp_rows(data: bytes) -> tuple[str, list[dict[str, Any]]]:
    sheet_name, table = pick_source_sheet(read_xlsx(data))
    if not table:
        raise ValueError("전표 행이 없습니다.")
    start = 0
    mapping = dict(LETTER_INDEX)
    if _looks_like_header(table[0]):
        mapping = _header_map(table[0])
        start = 1
    parsed: list[dict[str, Any]] = []
    for offset, row in enumerate(table[start:], start=start + 1):
        if not any(item not in (None, "") for item in row):
            continue
        account = as_text(_cell(row, mapping, "account"))
        desc = as_text(_cell(row, mapping, "desc_v"))
        paid_on = as_date(_cell(row, mapping, "paid_on")) or as_date(desc)
        kind = classify_row(account)
        p_raw = _cell(row, mapping, "p_value")
        parsed.append(
            {
                "excel_row": offset,
                "slip_no": as_text(_cell(row, mapping, "slip_no")) or "",
                "row_key": as_text(_cell(row, mapping, "row_key")) or "",
                "poster": as_text(_cell(row, mapping, "poster")) or "",
                "emp_no": as_text(_cell(row, mapping, "emp_no")) or "",
                "dept": as_text(_cell(row, mapping, "dept")) or "",
                "account": account or "",
                "p_value": as_text(p_raw) if kind != "vat" else None,
                "supply": as_money(p_raw) if kind == "vat" else None,
                "debit": as_money(_cell(row, mapping, "debit")),
                "credit": as_money(_cell(row, mapping, "credit")),
                "desc_v": desc,
                "shop": as_text(_cell(row, mapping, "shop")),
                "biz": as_text(_cell(row, mapping, "biz")),
                "paid_on": paid_on,
                "extra_ab": as_text(_cell(row, mapping, "extra_ab")),
                "currency": as_text(_cell(row, mapping, "currency")),
                "row_kind": kind,
                "raw_values": list(row),
            }
        )
    if not parsed:
        raise ValueError("전표 행이 없습니다.")
    return sheet_name, parsed


def rows_from_seed(raw_rows: list[list[Any]]) -> list[dict[str, Any]]:
    mapping = dict(LETTER_INDEX)
    parsed: list[dict[str, Any]] = []
    for offset, row in enumerate(raw_rows, start=1):
        account = as_text(_cell(row, mapping, "account"))
        desc = as_text(_cell(row, mapping, "desc_v"))
        paid_on = as_date(_cell(row, mapping, "paid_on")) or as_date(desc)
        kind = classify_row(account)
        p_raw = _cell(row, mapping, "p_value")
        parsed.append(
            {
                "excel_row": offset,
                "slip_no": as_text(_cell(row, mapping, "slip_no")) or "",
                "row_key": as_text(_cell(row, mapping, "row_key")) or "",
                "poster": as_text(_cell(row, mapping, "poster")) or "",
                "emp_no": as_text(_cell(row, mapping, "emp_no")) or "",
                "dept": as_text(_cell(row, mapping, "dept")) or "",
                "account": account or "",
                "p_value": as_text(p_raw) if kind != "vat" else None,
                "supply": as_money(p_raw) if kind == "vat" else None,
                "debit": as_money(_cell(row, mapping, "debit")),
                "credit": as_money(_cell(row, mapping, "credit")),
                "desc_v": desc,
                "shop": as_text(_cell(row, mapping, "shop")),
                "biz": as_text(_cell(row, mapping, "biz")),
                "paid_on": paid_on,
                "extra_ab": as_text(_cell(row, mapping, "extra_ab")),
                "currency": as_text(_cell(row, mapping, "currency")),
                "row_kind": kind,
                "raw_values": list(row),
            }
        )
    return parsed
