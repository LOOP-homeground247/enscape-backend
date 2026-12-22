from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import VerifyJob
from app.verify.service import new_id, process_job


async def seed_verify_job(db: AsyncSession) -> None:
    existing = await db.scalar(select(VerifyJob).limit(1))
    if existing is not None:
        if existing.current_run_id and existing.state == "검토 중":
            return
        await process_job(db, existing, sample=True, file_bytes=None, filename="sample.xlsx")
        return
    job = VerifyJob(
        id=new_id("job"),
        name="현재 정산",
        month="전체",
        department="전체 부서",
        state="분석 중",
        created_by="9001",
        progress=5,
        progress_label="작업 등록",
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    await process_job(db, job, sample=True, file_bytes=None, filename="sample.xlsx")
