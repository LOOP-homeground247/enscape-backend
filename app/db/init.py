from sqlalchemy import text

from app.db.base import Base
from app.db.seed import seed_catalog
from app.db.session import SessionLocal, engine
from app.db import models as _models  # noqa: F401  테이블 메타데이터를 등록한다.
from app.web.seed import seed_web
from app.verify.seed import seed_verify_job


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("ALTER TABLE projects ALTER COLUMN name TYPE VARCHAR(300)"))
        await conn.execute(text("ALTER TABLE receipts ADD COLUMN IF NOT EXISTS version INTEGER DEFAULT 1"))
        await conn.execute(text("ALTER TABLE receipts ADD COLUMN IF NOT EXISTS settlement_month VARCHAR(7)"))
        await conn.execute(text("ALTER TABLE receipts ADD COLUMN IF NOT EXISTS slip_no VARCHAR(64)"))
        await conn.execute(text("ALTER TABLE web_receipts ADD COLUMN IF NOT EXISTS version INTEGER DEFAULT 1"))
        await conn.execute(
            text(
                "UPDATE receipts SET settlement_month = LEFT(paid_on, 7) "
                "WHERE settlement_month IS NULL AND paid_on ~ '^20[0-9]{2}-[0-9]{2}'"
            )
        )
    async with SessionLocal() as session:
        await seed_catalog(session)
        await seed_web(session)
        await seed_verify_job(session)
