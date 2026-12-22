from __future__ import annotations

from typing import Any

from app.verify.normalize import same_money, same_text


def _candidate_score(evidence: dict[str, Any], bundle: dict[str, Any]) -> int:
    values = evidence.get("values") or {}
    score = 0
    hits = 0
    if evidence.get("slip_no") and evidence.get("slip_no") == bundle.get("slip_no"):
        score += 5
        hits += 1
    if evidence.get("receipt_id") and evidence.get("receipt_id") == bundle.get("row_key"):
        score += 8
        hits += 1
    if values.get("date") and values.get("date") == bundle.get("date"):
        score += 3
        hits += 1
    if same_text(values.get("shop"), bundle.get("shop")):
        score += 3
        hits += 1
    if same_money(values.get("total"), bundle.get("total")):
        score += 2
        hits += 1
    if hits < 2:
        return 0
    return score


def _exact(evidence: dict[str, Any], bundle: dict[str, Any]) -> bool:
    receipt_id = evidence.get("receipt_id")
    return bool(receipt_id and receipt_id == bundle.get("row_key"))


def _assign(
    evidence: dict[str, Any],
    bundle: dict[str, Any] | None,
    *,
    candidates: list[dict[str, Any]] | None = None,
    unmatched: bool = False,
    duplicate: bool = False,
    ambiguous: bool = False,
) -> dict[str, Any]:
    return {
        "evidence": evidence,
        "bundle": bundle,
        "candidates": candidates or [],
        "unmatched": unmatched,
        "duplicate": duplicate,
        "ambiguous": ambiguous,
    }


def match_transactions(
    evidence_items: list[dict[str, Any]],
    bundles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    used_bundle: set[int] = set()
    assigned: dict[str, dict[str, Any]] = {}

    for evidence in evidence_items:
        exact = [bundle for bundle in bundles if id(bundle) not in used_bundle and _exact(evidence, bundle)]
        if len(exact) == 1:
            used_bundle.add(id(exact[0]))
            assigned[evidence["receipt_id"]] = _assign(
                evidence,
                exact[0],
                ambiguous=bool(exact[0].get("ambiguous_vat")),
            )

    for evidence in evidence_items:
        if evidence["receipt_id"] in assigned:
            continue
        scored: list[tuple[int, dict[str, Any]]] = []
        for bundle in bundles:
            if id(bundle) in used_bundle:
                continue
            score = _candidate_score(evidence, bundle)
            if score:
                scored.append((score, bundle))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            assigned[evidence["receipt_id"]] = _assign(evidence, None, unmatched=True)
            continue
        best_score = scored[0][0]
        best = [bundle for score, bundle in scored if score == best_score]
        if len(best) > 1:
            assigned[evidence["receipt_id"]] = _assign(
                evidence,
                None,
                candidates=[
                    {
                        "rowKey": bundle.get("row_key"),
                        "slipNo": bundle.get("slip_no"),
                        "date": bundle.get("date"),
                        "shop": bundle.get("shop"),
                        "total": bundle.get("total"),
                    }
                    for bundle in best
                ],
                duplicate=True,
                ambiguous=True,
            )
            continue
        chosen = best[0]
        used_bundle.add(id(chosen))
        assigned[evidence["receipt_id"]] = _assign(
            evidence,
            chosen,
            ambiguous=bool(chosen.get("ambiguous_vat")),
        )

    results = [assigned[item["receipt_id"]] for item in evidence_items]
    for bundle in bundles:
        if id(bundle) in used_bundle:
            continue
        results.append(
            {
                "evidence": None,
                "bundle": bundle,
                "candidates": [],
                "unmatched": True,
                "duplicate": False,
                "ambiguous": False,
            }
        )
    return results
