from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.catalog import EMPLOYEES, EXPENSE_CATEGORIES, PROJECTS
from app.db.models import Employee, ExpenseCategory, Project


async def seed_catalog(db: AsyncSession) -> None:
    if await db.scalar(select(Employee.id).limit(1)) is None:
        db.add_all(Employee(**item) for item in EMPLOYEES)

    if await db.scalar(select(Project.id).limit(1)) is None:
        db.add_all(
            Project(id=item["id"], name=item["name"], sort_order=index)
            for index, item in enumerate(PROJECTS)
        )

    if await db.scalar(select(ExpenseCategory.account).limit(1)) is None:
        db.add_all(
            ExpenseCategory(
                account=item["account"],
                sort_order=index,
                subs=item["subs"],
            )
            for index, item in enumerate(EXPENSE_CATEGORIES)
        )

    await db.commit()
