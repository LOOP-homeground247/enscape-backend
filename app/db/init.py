from app.db.base import Base
from app.db.seed import seed_catalog
from app.db.session import SessionLocal, engine
from app.db import models as _models  # noqa: F401  테이블 메타데이터를 등록한다.


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as session:
        await seed_catalog(session)
