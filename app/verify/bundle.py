from __future__ import annotations

from typing import Any

from app.verify.normalize import as_money, same_text


def _desc_key(row: dict[str, Any]) -> str:
    text = str(row.get("desc_v") or "")
    return text[11:].strip() if len(text) >= 10 and text[4] == "-" else text.strip()


def _pair_score(cost: dict[str, Any], vat: dict[str, Any]) -> int:
    score = 0
    if cost.get("slip_no") and cost.get("slip_no") == vat.get("slip_no"):
        score += 2
    if cost.get("paid_on") and cost.get("paid_on") == vat.get("paid_on"):
        score += 3
    if same_text(cost.get("shop"), vat.get("shop")):
        score += 3
    if _desc_key(cost) and _desc_key(cost) == _desc_key(vat):
        score += 2
    cost_debit = as_money(cost.get("debit"))
    vat_supply = as_money(vat.get("supply"))
    amounts_agree = (
        cost_debit is not None and vat_supply is not None and float(cost_debit) == float(vat_supply)
    )
    if amounts_agree:
        score += 3
    elif cost_debit is not None and vat_supply is not None:
        return 0
    return score


def bundle_payments(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    costs = [row for row in rows if row.get("row_kind") == "cost"]
    vats = [row for row in rows if row.get("row_kind") == "vat"]
    used_vat: set[int] = set()
    bundles: list[dict[str, Any]] = []

    for cost in costs:
        best: dict[str, Any] | None = None
        best_score = 0
        ties = 0
        for vat in vats:
            marker = id(vat)
            if marker in used_vat:
                continue
            score = _pair_score(cost, vat)
            if score > best_score:
                best = vat
                best_score = score
                ties = 1
            elif score == best_score and score >= 6:
                ties += 1
        vat_row = best if best is not None and best_score >= 6 and ties == 1 else None
        if vat_row is not None:
            used_vat.add(id(vat_row))
        cost_debit = as_money(cost.get("debit")) or 0
        vat_debit = as_money(vat_row.get("debit")) if vat_row else None
        total = None
        if cost.get("debit") is not None or (vat_row and vat_row.get("debit") is not None):
            total = (cost_debit or 0) + (vat_debit or 0)
        supply = vat_row.get("supply") if vat_row else None
        bundles.append(
            {
                "slip_no": cost.get("slip_no") or (vat_row or {}).get("slip_no") or "",
                "row_key": cost.get("row_key") or "",
                "dept": cost.get("dept") or "",
                "emp_no": cost.get("emp_no") or "",
                "date": cost.get("paid_on") or (vat_row or {}).get("paid_on"),
                "shop": cost.get("shop") or (vat_row or {}).get("shop"),
                "biz": cost.get("biz") or (vat_row or {}).get("biz"),
                "total": total,
                "supply": supply,
                "vat": vat_debit if vat_row else None,
                "cost": cost_debit if cost.get("debit") is not None else None,
                "currency": cost.get("currency") or (vat_row or {}).get("currency"),
                "rows": [item for item in (cost, vat_row) if item],
                "ambiguous_vat": best_score >= 6 and ties > 1,
            }
        )

    for vat in vats:
        if id(vat) in used_vat:
            continue
        bundles.append(
            {
                "slip_no": vat.get("slip_no") or "",
                "row_key": vat.get("row_key") or "",
                "dept": vat.get("dept") or "",
                "emp_no": vat.get("emp_no") or "",
                "date": vat.get("paid_on"),
                "shop": vat.get("shop"),
                "biz": vat.get("biz"),
                "total": vat.get("debit"),
                "supply": vat.get("supply"),
                "vat": vat.get("debit"),
                "cost": None,
                "currency": vat.get("currency"),
                "rows": [vat],
                "ambiguous_vat": False,
            }
        )
    return bundles
