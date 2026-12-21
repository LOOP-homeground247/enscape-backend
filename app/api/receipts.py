import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.errors import ApiError
from app.db.models import ExpenseCategory, Receipt, User
from app.db.session import get_db
from app.ocr.recognize import recognize_receipt_image
from app.schemas.receipts import ReceiptList, ReceiptListItem, ReceiptSubmitResult, RecognitionBatch
from app.services.receipt_rules import (
    DOC_TYPES,
    FIELD_STATES,
    RECEIPT_STATUSES,
    TAX_KINDS,
    as_text,
    calc_net,
    issue_list,
    parse_money,
    receipt_status,
)
from app.services.storage import read_upload, save_bytes

router = APIRouter(prefix="/receipts", tags=["receipts"])


def isoformat(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def number_or_none(value: Any) -> int | float | None:
    if value is None:
        return None
    amount = float(value)
    return int(amount) if amount.is_integer() else amount


async def validate_account(db: AsyncSession, account: str, sub: str) -> None:
    category = await db.get(ExpenseCategory, account)
    if category is None:
        raise ApiError(400, "VALIDATION_ERROR", "계정과목이 올바르지 않습니다.")
    names = [
        str(item.get("name") or "").strip()
        for item in (category.subs or [])
        if isinstance(item, dict)
    ]
    names = [name for name in names if name]
    if names:
        if not sub:
            raise ApiError(400, "VALIDATION_ERROR", "세부계정은 필수입니다.")
        if sub not in names:
            raise ApiError(400, "VALIDATION_ERROR", "세부계정이 올바르지 않습니다.")
        return
    if sub:
        raise ApiError(400, "VALIDATION_ERROR", "세부계정이 없는 계정입니다.")


def validate_payload(raw: str) -> dict[str, Any]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "VALIDATION_ERROR", "제출 본문을 읽을 수 없습니다.") from exc
    if not isinstance(payload, dict):
        raise ApiError(400, "VALIDATION_ERROR", "제출 본문을 읽을 수 없습니다.")

    doc = as_text(payload.get("doc")) or "미확인"
    tax = as_text(payload.get("tax")) or "unknown"
    if doc not in DOC_TYPES:
        raise ApiError(400, "VALIDATION_ERROR", "서류 유형이 올바르지 않습니다.")
    if tax not in TAX_KINDS:
        raise ApiError(400, "VALIDATION_ERROR", "과세·면세 구분이 올바르지 않습니다.")

    account = as_text(payload.get("account"))
    sub = as_text(payload.get("sub"))
    project = as_text(payload.get("project"))
    if not account:
        raise ApiError(400, "VALIDATION_ERROR", "계정과목은 필수입니다.")
    if not project:
        raise ApiError(400, "VALIDATION_ERROR", "프로젝트는 필수입니다.")

    values = payload.get("values") or {}
    states = payload.get("states") or {}
    people = payload.get("people") or []
    if not isinstance(values, dict) or not isinstance(states, dict) or not isinstance(people, list):
        raise ApiError(400, "VALIDATION_ERROR", "제출 본문 형식이 올바르지 않습니다.")

    for state in states.values():
        if state not in FIELD_STATES:
            raise ApiError(400, "VALIDATION_ERROR", "항목 상태 값이 올바르지 않습니다.")

    cleaned_people = []
    for person in people:
        if not isinstance(person, dict):
            raise ApiError(400, "VALIDATION_ERROR", "동반 인원 형식이 올바르지 않습니다.")
        person_type = as_text(person.get("type"))
        if person_type not in {"사내", "외부"}:
            raise ApiError(400, "VALIDATION_ERROR", "동반 인원 구분은 사내 또는 외부여야 합니다.")
        cleaned_people.append(
            {
                "name": as_text(person.get("name")),
                "type": person_type,
                "detail": as_text(person.get("detail")),
            }
        )

    evidence_choice = as_text(payload.get("evidenceChoice"))
    if evidence_choice not in {"", "yes", "no"}:
        raise ApiError(400, "VALIDATION_ERROR", "추가 증빙 선택이 올바르지 않습니다.")

    return {
        "doc": doc,
        "tax": tax,
        "values": {key: as_text(values.get(key, "")) for key in values} | {
            key: as_text(values.get(key, ""))
            for key in ("biz", "merchant", "date", "approval", "total", "supply", "exempt", "vat")
        },
        "states": states,
        "account": account,
        "sub": sub,
        "project": project,
        "people": cleaned_people,
        "note": as_text(payload.get("note")),
        "evidenceChoice": evidence_choice,
    }


@router.post("/recognize", response_model=RecognitionBatch)
async def recognize_receipt(
    _: Annotated[User, Depends(get_current_user)],
    file: Annotated[UploadFile, File()],
    model: Annotated[str | None, Form()] = None,
) -> RecognitionBatch:
    data, content_type, filename = await read_upload(file, images_only=True)
    return await recognize_receipt_image(data, content_type, filename, model)


@router.post("", response_model=ReceiptSubmitResult)
async def submit_receipt(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    payload: Annotated[str, Form()],
    receipt: Annotated[UploadFile, File()],
    evidence: Annotated[list[UploadFile] | None, File()] = None,
) -> ReceiptSubmitResult:
    body = validate_payload(payload)
    await validate_account(db, body["account"], body["sub"])
    receipt_data, _, receipt_name = await read_upload(receipt, images_only=True)

    evidence_files = [item for item in (evidence or []) if item.filename]
    stored_evidence: list[tuple[bytes, str]] = []
    for item in evidence_files:
        data, _, name = await read_upload(item, images_only=False)
        stored_evidence.append((data, name))

    issues = issue_list(body, len(stored_evidence))
    status = receipt_status(issues)
    net_amount = calc_net(body["values"])
    receipt_id = f"rcpt_{uuid.uuid4().hex[:8]}"
    receipt_path = save_bytes(user.id, receipt_id, "receipt", receipt_name, receipt_data)
    evidence_paths = [
        save_bytes(user.id, receipt_id, f"evidence_{index}", name, data)
        for index, (data, name) in enumerate(stored_evidence, start=1)
    ]

    record = Receipt(
        id=receipt_id,
        user_id=user.id,
        doc=body["doc"],
        tax=body["tax"],
        merchant=body["values"].get("merchant", ""),
        paid_on=body["values"].get("date", ""),
        sub=body["sub"],
        total=parse_money(body["values"].get("total", "")),
        status=status,
        payload=body,
        issues=issues,
        net_amount=net_amount,
        receipt_path=receipt_path,
        evidence_paths=evidence_paths,
        submitted_at=datetime.now(UTC),
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return ReceiptSubmitResult(
        id=record.id,
        status=record.status,
        issues=record.issues,
        netAmount=number_or_none(record.net_amount),
        submittedAt=isoformat(record.submitted_at),
    )


@router.get("", response_model=ReceiptList)
async def list_receipts(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    status: str = Query(default="all"),
) -> ReceiptList:
    if status not in {"all", *RECEIPT_STATUSES}:
        raise ApiError(400, "VALIDATION_ERROR", "상태 값이 올바르지 않습니다.")

    stmt = select(Receipt).where(Receipt.user_id == user.id).order_by(Receipt.submitted_at.desc())
    if status != "all":
        stmt = stmt.where(Receipt.status == status)
    records = (await db.scalars(stmt)).all()
    return ReceiptList(
        items=[
            ReceiptListItem(
                id=item.id,
                merchant=item.merchant,
                date=item.paid_on,
                sub=item.sub,
                total=number_or_none(item.total),
                status=item.status,
                submittedAt=isoformat(item.submitted_at),
            )
            for item in records
        ]
    )
