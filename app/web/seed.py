import json
from copy import deepcopy
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password
from app.db.models import WebErpRow, WebMeta, WebPerson, WebReceipt
from app.web.rules import apply_inspection, now_label

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "web_seed.json"


def _load_seed() -> dict:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


def _person_id(row: list) -> str:
    return str(row[5])


async def seed_web(db: AsyncSession) -> None:
    existing = await db.scalar(select(WebPerson.id).limit(1))
    if existing is not None:
        return

    seed = _load_seed()
    password_hash = hash_password(settings.WEB_DEMO_PASSWORD)

    db.add_all(
        WebPerson(
            id=item["id"],
            name=item["name"],
            department=item["dept"],
            password_hash=password_hash,
        )
        for item in seed["people"]
    )

    for record in seed["records"]:
        item = deepcopy(record)
        item.setdefault("history", [])
        item["requested"] = bool(item.get("requested"))
        item["reason"] = item.get("reason") or ""
        apply_inspection(item)
        db.add(
            WebReceipt(
                id=item["id"],
                person_id=item["person"],
                slip=item["slip"],
                img=item.get("img"),
                ai=item["ai"],
                employee=item["employee"],
                submitted=item.get("submitted"),
                erp=item.get("erp"),
                erp_original=item.get("erpOriginal"),
                status=item["status"],
                reason=item["reason"],
                history=item["history"],
                requested=item["requested"],
                rotation=int(item.get("rotation") or 0),
            )
        )

    for row in seed["rawRows"]:
        db.add(WebErpRow(kind="current", person_id=_person_id(row), values=row))
        db.add(WebErpRow(kind="original", person_id=_person_id(row), values=deepcopy(row)))

    db.add(
        WebMeta(
            id=1,
            raw_headers=seed["rawHeaders"],
            source_scope=seed["sourceScope"],
            batch_running=False,
            batch_checked_at=now_label(),
            batch_number=1,
        )
    )
    await db.commit()
